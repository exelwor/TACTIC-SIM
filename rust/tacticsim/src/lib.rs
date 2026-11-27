//! Optional future Rust hot path for TACTIC SIM.
//!
//! This crate is a v0.1 skeleton only. It contains a small pure probability
//! helper and is intentionally NOT wired to the Python package: the Python
//! implementation is the reference one. A future release may call this code
//! from Python for very large Monte Carlo runs.

/// Combine an intrinsic technique probability with the blocking strength of
/// zero or more controls: `p * product(1 - block)`.
///
/// The result is clamped to `[0.0, 1.0]`. Invalid strengths are ignored so
/// this function stays total and deterministic.
pub fn effective_probability(probability: f64, blocks: &[f64]) -> f64 {
    let mut value = probability.clamp(0.0, 1.0);
    for &block in blocks {
        if (0.0..=1.0).contains(&block) {
            value *= 1.0 - block;
        }
    }
    value.clamp(0.0, 1.0)
}

#[cfg(test)]
mod tests {
    use super::effective_probability;

    #[test]
    fn combines_two_controls() {
        let value = effective_probability(0.8, &[0.5, 0.25]);
        assert!((value - 0.3).abs() < 1e-9, "got {value}");
    }

    #[test]
    fn clamps_invalid_inputs() {
        assert_eq!(effective_probability(2.0, &[0.5]), 0.5);
        assert_eq!(effective_probability(0.5, &[1.0]), 0.0);
    }
}
