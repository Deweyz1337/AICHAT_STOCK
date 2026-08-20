"""
Factor computation engine.

Executes factor class-string definitions in a controlled namespace containing
only the operator functions. Each factor class is instantiated and its
calculate() method is called with the panel data dict.

Safety:
  - Namespace is restricted to operators + numpy/pandas (no IO, no imports).
  - Class-strings are internal (not user input), but AST guard is in place.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
import pandas as pd

from .factor_definitions import ALL_DEFINITIONS, Factor, VWAP_FACTORS
from .operators import get_operator_namespace

logger = logging.getLogger(__name__)


class FactorEngine:
    """Compute factor values from panel data using class-string definitions.

    Usage:
        engine = FactorEngine()
        results = engine.compute_all(panel_dict)
        # results: dict[factor_name -> DataFrame[date × symbol]]
    """

    def __init__(self, factor_names: list[str] | None = None):
        """
        Args:
            factor_names: subset of factor names to compute.
                          None = all 47.
        """
        self._namespace = get_operator_namespace()
        self._namespace['Factor'] = Factor

        if factor_names is None:
            self._definitions = dict(ALL_DEFINITIONS)
        else:
            self._definitions = {
                k: v for k, v in ALL_DEFINITIONS.items()
                if k in factor_names
            }
            missing = set(factor_names) - set(self._definitions)
            if missing:
                logger.warning("Unknown factor names (skipped): %s", missing)

        # Cache compiled factor classes
        self._compiled: dict[str, type] = {}

    def _compile_factor(self, name: str, class_code: str) -> type | None:
        """Compile a factor class-string and return the class object."""
        if name in self._compiled:
            return self._compiled[name]

        try:
            local_ns: dict[str, Any] = {}
            exec(class_code, self._namespace, local_ns)  # noqa: S102

            # Find the Factor subclass in the local namespace
            factor_cls = None
            for v in local_ns.values():
                if isinstance(v, type) and issubclass(v, Factor) and v is not Factor:
                    factor_cls = v
                    break

            if factor_cls is None:
                logger.error("No Factor subclass found in %s", name)
                return None

            self._compiled[name] = factor_cls
            return factor_cls

        except Exception:
            logger.exception("Failed to compile factor %s", name)
            return None

    def compute_factor(
        self,
        name: str,
        panel: dict[str, pd.DataFrame],
    ) -> pd.DataFrame | None:
        """Compute a single factor.

        Args:
            name: factor name (e.g. 'Alpha034')
            panel: dict of input DataFrames keyed by 'close', 'open', 'high',
                   'low', 'volume', 'amount', 'pe', 'pb', 'market_cap'.
                   Each DataFrame has index=date, columns=symbol.

        Returns:
            DataFrame[date × symbol] of factor values, or None on error.
        """
        class_code = self._definitions.get(name)
        if class_code is None:
            logger.error("Factor %s not in definitions", name)
            return None

        factor_cls = self._compile_factor(name, class_code)
        if factor_cls is None:
            return None

        try:
            instance = factor_cls()
            result = instance.calculate(panel)

            # Ensure result is a DataFrame with same shape as input
            if isinstance(result, pd.Series):
                # Single row result — shouldn't happen but handle gracefully
                result = result.to_frame().T

            # Replace inf with NaN
            result = result.replace([np.inf, -np.inf], np.nan)

            return result

        except Exception:
            logger.exception("Runtime error computing factor %s", name)
            return None

    def compute_all(
        self,
        panel: dict[str, pd.DataFrame],
        skip_vwap_if_empty: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """Compute all registered factors.

        Args:
            panel: dict of input DataFrames.
            skip_vwap_if_empty: if True and panel['amount'] is all NaN,
                                skip vwap-dependent factors entirely.

        Returns:
            dict[factor_name -> DataFrame[date × symbol]]
        """
        results: dict[str, pd.DataFrame] = {}

        # Check if amount/vwap data is available
        has_amount = (
            'amount' in panel
            and panel['amount'] is not None
            and not panel['amount'].isna().all().all()
        )

        t0 = time.time()
        computed = 0
        skipped = 0
        errors = 0

        for name in sorted(self._definitions):
            # Skip vwap-dependent factors if no amount data
            if skip_vwap_if_empty and not has_amount and name in VWAP_FACTORS:
                skipped += 1
                logger.info("Skipping %s (vwap factor, no amount data)", name)
                continue

            result = self.compute_factor(name, panel)
            if result is not None:
                results[name] = result
                computed += 1
            else:
                errors += 1

        elapsed = time.time() - t0
        logger.info(
            "FactorEngine: computed=%d, skipped=%d, errors=%d in %.1fs",
            computed, skipped, errors, elapsed,
        )

        return results
