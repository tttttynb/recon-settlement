"""Matching engine — exact, fuzzy, multi-pass reconciliation."""
from recon.matching.base import BaseMatcher, MatchResult
from recon.matching.exact import ExactMatcher
from recon.matching.fuzzy import FuzzyMatcher
from recon.matching.multipass import MultiPassOrchestrator
from recon.matching.blocking import BlockingKeyGenerator
from recon.matching.scoring import ConfidenceScorer
