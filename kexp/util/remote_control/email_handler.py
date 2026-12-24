import imaplib
import email
from email.utils import getaddresses, parsedate_to_datetime
import logging
import re
import time
from datetime import datetime, timezone

from waxx.util.notifications import send_email, _load_credentials

logger = logging.getLogger(__name__)

CHECK_EMAIL_INTERVAL = 10
MAX_MESSAGE_AGE_SECONDS = 120

# A text arrives as an email from 1<Google Voice number>.1<sender's phone>.<varies>@txt.voice.google.com
TEXT_SENDER_PATTERN = re.compile(r'1(\d{10})\.1(\d{10})\.[^.@\s]+@txt\.voice\.google\.com', re.ASCII)

# Name Gmail's receiving server gives itself in the Authentication-Results header it adds
GMAIL_AUTHSERV_ID = "mx.google.com"
# Domains Gmail may report the DMARC pass of a Google Voice message under (the sender's own
# domain, or google.com, whose DMARC policy covers it)
GOOGLE_VOICE_DMARC_DOMAINS = ("txt.voice.google.com", "google.com")


def _strip_quotes_and_comments(value):
    """Remove quoted strings and (nested) comments from a header value. Both can hold text the
    sender chose. Returns None if a quote or a comment is not closed."""
    out, depth, quoted, i = [], 0, False, 0
    while i < len(value):
        c = value[i]
        if c == "\\" and (quoted or depth):
            i += 2
            continue
        if quoted:
            quoted = c != '"'
        elif c == "(":
            depth += 1
        elif c == ")" and depth:
            depth -= 1
        elif not depth:
            if c == '"':
                quoted = True
            else:
                out.append(c)
        i += 1
    return None if quoted or depth else "".join(out)


def is_verified_google_voice_message(msg):
    """True if Gmail recorded that the From domain is genuine (DMARC pass for Google Voice).

    Only the first Authentication-Results header counts: Gmail adds its own above everything the
    sender wrote, so a copy inside a faked message sits lower. Anything missing, repeated or
    unexpected is refused.
    """
    headers = msg.get_all("Authentication-Results") or []
    if not headers:
        return False
    text = _strip_quotes_and_comments(str(headers[0]))
    if text is None:
        return False
    server, *results = [part.split() for part in text.lower().split(";")]
    if not server or server[0] != GMAIL_AUTHSERV_ID:
        return False
    dmarc = [r for r in results if r and r[0].startswith("dmarc=")]
    if len(dmarc) != 1 or dmarc[0][0] != "dmarc=pass":
        return False
    domains = [t[len("header.from="):] for t in dmarc[0] if t.startswith("header.from=")]
    return len(domains) == 1 and domains[0] in GOOGLE_VOICE_DMARC_DOMAINS


class EmailHandler:
    """
    Reads commands from the lab's Gmail inbox and sends notices and replies.

    Commands are accepted from text messages only. Texts to the lab's Google Voice number arrive
    in the inbox as emails from Google Voice; ordinary emails are refused, whoever sent them.

    The Google Voice number and the Slack channel address are not in this public repository:
    RemoteControl reads them from the settings file on the lab's Google Drive
    (kexp.util.remote_control.rc_config) and sets ``gvoice_number`` and ``slack_channel``.
    """

    def __init__(self, process_commands_method, parse_commands_method,
                  phone_whitelist=None,
                  gvoice_number="", slack_email=""):

        self.process_commands = process_commands_method
        self.parse_commands = parse_commands_method

        self.email_address, self.email_password = _load_credentials()
        self.phone_whitelist = list(phone_whitelist or [])
        self.gvoice_number = gvoice_number
        self.slack_channel = slack_email

        # Email server configuration
        self.imap_server = "imap.gmail.com"

    def print_instructions(self):
        gv = self.gvoice_number
        gvnumber = f"{gv[:3]}-{gv[3:6]}-{gv[6:]}" if gv else "(no Google Voice number configured)"
        logger.debug(f"Email check success. Text commands to {gvnumber}.")
    
    def connect_to_email(self):
        """Connect to Gmail IMAP server"""
        try:
            mail = imaplib.IMAP4_SSL(self.imap_server)
            mail.login(self.email_address, self.email_password)
            self.print_instructions()
            return mail
        except Exception as e:
            logger.error(f"Failed to connect to email server: {e}")
            return None
    
    def get_text_sender(self, sender_email):
        """Return the 10-digit phone a text came from, or None if the address is not that of a
        text to the lab's Google Voice number (an ordinary email, for example)."""
        match = TEXT_SENDER_PATTERN.fullmatch(sender_email.lower().strip())
        if not match or not self.gvoice_number or match.group(1) != self.gvoice_number:
            return None
        return match.group(2)

    def is_sender_whitelisted(self, sender_email):
        """Check that the sender is a text from a whitelisted phone. Emails never are."""
        phone = self.get_text_sender(sender_email)
        return phone is not None and phone in self.phone_whitelist

    def extract_sender_email(self, msg):
        """Return the address in the From header, or "" unless there is exactly one."""
        addresses = getaddresses([str(h) for h in msg.get_all('From', [])])
        return addresses[0][1] if len(addresses) == 1 else ""

    def send_slack_notification(self, message, subject='K-Exp Control Notification', recipient=None):
        """
        Send a notification message to the Slack channel.
        Credentials are loaded from the shared Google Drive credential file.
        """
        recipient = recipient or self.slack_channel

        if not recipient:
            logger.warning("No Slack channel configured")
            return False

        try:
            send_email(recipient, subject, message)
            logger.info("Slack notification sent successfully")
            return True
        except Exception as e:
            logger.error(f"Failed to send Slack notification: {e}")
            return False
    
    def send_response_email(self, recipient, subject, body):
        """Send a response email to the sender."""
        try:
            send_email(recipient, subject, body)
            logger.info(f"Response email sent to {recipient}")
            return True
        except Exception as e:
            logger.error(f"Failed to send response email: {e}")
            return False
    
    def extract_email_body(self, msg):
        """Extract email body from message"""
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True).decode('utf-8')
                    break
        else:
            body = msg.get_payload(decode=True).decode('utf-8')
        return body
    
    def process_email(self, msg):
        """
        Run the commands in one inbox message, if it is a text from a whitelisted phone.

        Args:
            msg: Email message object
        """
        try:
            if self.is_message_stale(msg):
                logger.debug("Ignoring stale message older than %ss", MAX_MESSAGE_AGE_SECONDS)
                return

            sender_email = self.extract_sender_email(msg)
            phone = self.get_text_sender(sender_email)
            if phone is None:
                logger.warning(f"Refused a message that is not a text to the lab's Google Voice "
                               f"number (sender: {sender_email or 'unreadable'})")
                return
            if not self.is_sender_whitelisted(sender_email):
                logger.warning(f"Refused a text from non-whitelisted phone: {phone}")
                return
            if not is_verified_google_voice_message(msg):
                logger.warning(f"Refused a message that claims to be a text from {phone}: "
                               f"Gmail did not confirm that Google Voice sent it")
                return
            logger.info(f"Received text from whitelisted phone: {phone}")

            # Extract email body
            body = self.extract_email_body(msg)
            
            # Process commands using the provided command processor
            commands = self.parse_commands(body)
            if not commands:
                logger.debug("No valid commands found in email")
                return
            
            self.process_commands(phone, commands)
            
        except Exception as e:
            logger.error(f"Error processing email: {e}")

    def is_message_stale(self, msg, max_age_seconds=MAX_MESSAGE_AGE_SECONDS):
        """Return True if message Date header is older than max_age_seconds."""
        date_header = msg.get('Date')
        if not date_header:
            logger.warning("Message missing Date header; ignoring for safety")
            return True

        try:
            message_time = parsedate_to_datetime(date_header)
            if message_time.tzinfo is None:
                # Date without timezone is treated as UTC to keep behavior deterministic.
                message_time = message_time.replace(tzinfo=timezone.utc)

            age_seconds = (datetime.now(timezone.utc) - message_time.astimezone(timezone.utc)).total_seconds()
            return age_seconds > max_age_seconds
        except Exception as e:
            logger.warning(f"Failed to parse message Date header '{date_header}': {e}; ignoring message")
            return True
        
    def check_emails(self):
        """
        Check for new emails and process them
        
        Args:
            command_processor: Function that takes (email_body, sender_email) and returns results
        """
        mail = self.connect_to_email()
        if not mail:
            raise ConnectionError("Failed to connect to email server")
        
        try:
            # Select the inbox
            mail.select("INBOX")
            # Search for unseen emails
            status, messages = mail.search(None, "UNSEEN")
            if status == "OK":
                email_ids = messages[0].split()
                for email_id in email_ids:
                    # Fetch the email
                    status, msg_data = mail.fetch(email_id, "(RFC822)")
                    if status == "OK":
                        # Parse the email
                        msg = email.message_from_bytes(msg_data[0][1])
                        # Process the email
                        self.process_email(msg)
                        # Mark as read
                        mail.store(email_id, '+FLAGS', '\\Seen')
            mail.logout()
            
        except Exception as e:
            logger.error(f"Error checking emails: {e}")
            try:
                mail.logout()
            except:
                pass
    
    def add_to_whitelist(self, phone_number):
        """
        Add a phone number to the whitelist. Returns False if it is not a 10-digit number
        (email addresses cannot send commands).

        Args:
            phone_number (str): 10-digit phone number; spaces, dashes and parentheses are ignored
        """
        clean_phone = re.sub(r'[\s()-]', '', phone_number)
        if not re.fullmatch(r'[0-9]{10}', clean_phone):
            logger.error(f"Not added to the whitelist: {phone_number}. Must be a 10-digit phone number.")
            return False

        if clean_phone in self.phone_whitelist:
            logger.info(f"Phone number {clean_phone} already in whitelist")
            return True

        # Kept even without a Google Voice number, so saving the whitelist never drops it
        self.phone_whitelist.append(clean_phone)
        if self.gvoice_number:
            logger.info(f"Added phone {clean_phone} to whitelist")
        else:
            logger.error(f"No Google Voice number in the Remote Control settings file: "
                         f"texts from {clean_phone} will be refused until it is set.")
        return True

    def get_phone_whitelist(self):
        """Return the current phone number whitelist"""
        return self.phone_whitelist.copy()
    
    def should_ignore_command(self, command, value):
        """
        Check if a command should be ignored (filtered out without logging)
        Returns True if the command should be ignored
        """
        # Commands to ignore regardless of value
        always_ignored_commands = {'to'}
        if command in always_ignored_commands:
            return True

        # Commands to ignore (Google Voice auto-generated content)
        ignored_commands = {
            '<https': ['//voice.google.com>', '//productforums.google.com/forum/#!forum/voice>', '//voice.google.com/settings#messaging>.', '//voice.google.com> help center'],
            '<https://support.google.com/voice#topic': ['1707989> help forum'],
            'google': ['llc'],
            'your account <https': ['//voice.google.com> help center']
        }
        
        return command in ignored_commands and value in ignored_commands.get(command, [])

    def run_continuous(self, check_interval=CHECK_EMAIL_INTERVAL,
                       on_poll_complete=None, stop_flag=None):
        """
        Run the controller continuously, checking for new emails
        at specified intervals (in seconds).

        Args:
            check_interval: Seconds between polls.
            on_poll_complete: Optional callable(success: bool) called after each
                poll attempt.  Intended for GUI status indicators.
            stop_flag: Optional callable that returns True when the loop should exit.
                Useful for stopping from a QThread without KeyboardInterrupt.
        """
        logger.info(f"Starting command controller with {check_interval}s check interval.\n")
        
        while True:
            if stop_flag is not None and stop_flag():
                logger.info("Command controller stopped.")
                break
            try:
                self.check_emails()
                if on_poll_complete is not None:
                    on_poll_complete(True)
                time.sleep(check_interval)
            except KeyboardInterrupt:
                logger.info("Command controller stopped by user")
                break
            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                if on_poll_complete is not None:
                    on_poll_complete(False)
                time.sleep(check_interval)