import os
import sys
import numpy as np
import pandas as pd

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.tools.statistics import (
    MAX_STATS_SAMPLE_ROWS,
    apply_benjamini_hochberg,
    calculate_categorical_stats,
    calculate_correlations,
    calculate_descriptive_stats,
    run_chi_square_test,
    run_hypothesis_tests,
)


def test_task1_fdr_benjamini_hochberg():
    # Multiple raw p-values, including borderline values that become non-significant after BH
    tests = [
        {"test_name": "T1", "p_value": 0.002},
        {"test_name": "T2", "p_value": 0.021},
        {"test_name": "T3", "p_value": 0.038},
        {"test_name": "T4", "p_value": 0.049},
        {"test_name": "T5", "p_value": float("nan")},
    ]
    out = apply_benjamini_hochberg(tests, alpha=0.05)

    # T1 (0.002 * 4 / 1 = 0.008) -> significant; T2..T4 (min >= 0.042? wait: 0.021*4/2=0.042, 0.038*4/3=0.0507, 0.049*4/4=0.049 -> monotonic 0.049)
    assert out[0]["p_value"] == 0.002
    assert 0.0 <= out[0]["adjusted_p_value"] <= 1.0
    assert out[0]["adjusted_significant"] is True
    assert out[0]["significant"] is True

    # T3 raw p=0.038 < 0.05, but BH adjusted = 0.049? Wait: 0.038*4/3 = 0.05067, clamped by T4 (0.049*4/4=0.049) -> let's test explicit non-sig case too
    tests2 = [
        {"test_name": "A", "p_value": 0.03},
        {"test_name": "B", "p_value": 0.04},
        {"test_name": "C", "p_value": 0.80},
    ]
    out2 = apply_benjamini_hochberg(tests2, alpha=0.05)
    # 0.03 * 3 / 1 = 0.09 >= 0.05 -> raw significant, adjusted non-significant!
    assert out2[0]["raw_significant"] is True
    assert out2[0]["adjusted_p_value"] == 0.06  # min(0.09, 0.04*3/2=0.06)
    assert out2[0]["adjusted_significant"] is False
    assert out2[0]["significant"] is False

    # Monotonicity across sorted raw p-values
    valid_adj = [t["adjusted_p_value"] for t in out2]
    assert valid_adj == sorted(valid_adj)
    assert all(0.0 <= v <= 1.0 for v in valid_adj)

    # NaN p-value handled safely
    assert out[4]["p_value"] is None
    assert out[4]["adjusted_p_value"] is None
    assert out[4]["significant"] is False

    # Empty list
    assert apply_benjamini_hochberg([]) == []


def test_task2_chi_square_expected_frequency_validation():
    # 1. Sufficiently large expected frequencies (all >= 5)
    s1_large = pd.Series(["A"] * 40 + ["B"] * 40)
    s2_large = pd.Series(["X"] * 25 + ["Y"] * 15 + ["X"] * 10 + ["Y"] * 30)
    res_large = run_chi_square_test(s1_large, s2_large, "cat1", "cat2")
    assert res_large is not None
    assert res_large["reliable"] is True
    assert res_large["warning"] is None
    assert res_large["low_expected_cells"] == 0
    assert res_large["expected_min"] >= 5.0

    # 2. Sparse contingency table (expected < 5)
    s1_sparse = pd.Series(["A", "A", "B", "B", "C", "C", "C"])
    s2_sparse = pd.Series(["X", "Y", "X", "Y", "X", "Z", "Z"])
    res_sparse = run_chi_square_test(s1_sparse, s2_sparse, "cat1", "cat2")
    assert res_sparse is not None
    assert res_sparse["reliable"] is False
    assert res_sparse["low_expected_cells"] > 0
    assert "expected frequency < 5" in res_sparse["warning"]

    # 3. Single-category / degenerate table -> returns None, no fabricated p-value
    s1_single = pd.Series(["A", "A", "A", "A"])
    s2_single = pd.Series(["X", "Y", "X", "Y"])
    assert run_chi_square_test(s1_single, s2_single, "c1", "c2") is None

    # 4. Empty / all-NaN input -> returns None
    assert run_chi_square_test(pd.Series([], dtype=object), pd.Series([], dtype=object), "c1", "c2") is None


def test_task3_correlation_sample_requirements_and_25k_cap():
    # 1. Sufficient observations
    rng = np.random.default_rng(42)
    df_ok = pd.DataFrame({
        "a": rng.normal(0, 1, 50),
        "b": rng.normal(0, 1, 50),
    })
    df_ok["c"] = df_ok["a"] * 2.0 + 1.0
    corr_ok = calculate_correlations(df_ok, ["a", "b", "c"])
    assert corr_ok["insufficient_data"] is False
    assert corr_ok["min_periods_required"] == 10
    assert corr_ok["x"] == ["a", "b", "c"]
    assert corr_ok["strongest_positive"][0]["correlation"] > 0.99
    assert corr_ok["matrix"] == corr_ok["z"]

    # 2. Only 3 overlapping observations (despite 20 rows total)
    df_overlap = pd.DataFrame({
        "a": [1.0, 2.0, 3.0] + [np.nan] * 17,
        "b": [2.0, 4.0, 6.0] + [np.nan] * 17,
    })
    corr_sparse = calculate_correlations(df_overlap, ["a", "b"])
    assert corr_sparse["insufficient_data"] is True
    assert corr_sparse["strongest_positive"] == []
    assert corr_sparse["warning"] is not None

    # 3. Fewer than 2 numeric columns -> consistent schema
    corr_one = calculate_correlations(df_ok, ["a"])
    assert set(corr_one.keys()) == set(corr_ok.keys())
    assert corr_one["insufficient_data"] is True
    assert corr_one["x"] == []

    # 4. > 25,000 rows retains 25,000 cap & deterministic result
    n_big = 26000
    df_big = pd.DataFrame({
        "x": np.arange(n_big, dtype=float),
        "y": np.arange(n_big, dtype=float) * 3.0,
    })
    corr_big_1 = calculate_correlations(df_big, ["x", "y"])
    corr_big_2 = calculate_correlations(df_big, ["x", "y"])
    assert corr_big_1["sampled"] is True
    assert corr_big_1["sample_size"] == MAX_STATS_SAMPLE_ROWS
    assert corr_big_1["min_periods_required"] == int(0.05 * MAX_STATS_SAMPLE_ROWS)
    assert corr_big_1 == corr_big_2


def test_task4_numeric_coercion_for_ttest_and_anova():
    # Mixed numeric strings, invalid strings, NaN, and inf should not crash
    df_mixed = pd.DataFrame({
        "group": ["G1"] * 8 + ["G2"] * 8,
        "val": ["10", "12", "11", "bad", "13", "inf", "14", "15", "20", "22", "nan", "24", "25", "-inf", "26", "27"],
    })
    tests = run_hypothesis_tests(df_mixed, ["val"], ["group"])
    assert len(tests) == 1
    assert tests[0]["test_name"] == "Independent t-test"
    assert np.isfinite(tests[0]["p_value"])
    assert "adjusted_p_value" in tests[0]

    # 3-group ANOVA with numeric strings
    df_anova = pd.DataFrame({
        "grp": ["A"] * 6 + ["B"] * 6 + ["C"] * 6,
        "score": ["1", "2", "3", "4", "5", "6", "10", "11", "12", "13", "14", "15", "20", "21", "22", "23", "24", "25"],
    })
    anova_tests = run_hypothesis_tests(df_anova, ["score"], ["grp"])
    assert len(anova_tests) == 1
    assert anova_tests[0]["test_name"] == "One-way ANOVA"
    assert anova_tests[0]["adjusted_significant"] is True

    # Insufficient sample sizes (< 5 per group) -> safely skipped, no crash
    df_tiny = pd.DataFrame({
        "grp": ["A", "A", "B", "B"],
        "score": [1.0, 2.0, 10.0, 11.0],
    })
    assert run_hypothesis_tests(df_tiny, ["score"], ["grp"]) == []


def test_task5_descriptive_and_categorical_compatibility():
    df = pd.DataFrame({
        "num": [10.0, 20.0, np.inf, np.nan, 30.0],
        "cat": ["x", "x", "y", None, "x"],
    })
    desc = calculate_descriptive_stats(df, ["num"])
    assert len(desc) == 1
    assert desc[0]["count"] == 3
    assert desc[0]["mean"] == 20.0

    cat = calculate_categorical_stats(df, ["cat"])
    assert len(cat) == 1
    assert cat[0]["most_frequent"] == "x"
    assert cat[0]["missing_values"] == 1
