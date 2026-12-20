"""Shared numerical constants for reproducible confidence intervals."""
from scipy.stats import norm

Z975 = float(norm.ppf(0.975))
