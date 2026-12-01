from .feedback import (
	FeedbackReplay,
	FeedbackReplayCore,
	FeedbackReplayResult,
)

from .rabi_posterior import (
	RabiPosterior,
	RabiPosteriorResult,
	RabiJointPosterior,
	RabiJointPosteriorResult,
	RabiCalibration,
	simulate_pulse_train_apd,
	draw_t_raman_pulse_list,
	GOF_EXCESS_NOISE_LIMIT,
)


def __getattr__(name):
	# the optimizers live in the analysis repo (see kexp.analysis.feedback)
	import sys
	feedback = sys.modules[__name__ + ".feedback"]   # loaded above; `from . import` would recurse here
	if name in feedback._MOVED_TO_ANALYSIS:
		return getattr(feedback, name)
	raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
