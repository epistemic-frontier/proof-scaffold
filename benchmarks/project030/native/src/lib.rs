//! Experimental replay of closed RPN blocks between Python checkpoint boundaries.
mod packed;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashMap;

type Formula = Vec<String>;
type Rule = (Vec<(bool, Formula)>, Formula);
type Fault = (usize, &'static str, Formula, Formula);

#[pyclass]
struct Kernel {
    hypotheses: HashMap<String, Formula>,
    rules: HashMap<String, Rule>,
}

fn substitute(expr: &[String], bindings: &HashMap<&str, &[String]>) -> Formula {
    let mut out = Vec::new();
    for token in expr {
        if let Some(replacement) = bindings.get(token.as_str()) {
            out.extend_from_slice(replacement);
        } else {
            out.push(token.clone());
        }
    }
    out
}

#[pymethods]
impl Kernel {
    #[new]
    fn new(hypotheses: HashMap<String, Formula>, rules: HashMap<String, Rule>) -> PyResult<Self> {
        for (hyps, _) in rules.values() {
            if hyps
                .iter()
                .any(|(floating, expr)| *floating && expr.len() != 2)
            {
                return Err(PyValueError::new_err("malformed floating hypothesis"));
            }
        }
        Ok(Self { hypotheses, rules })
    }

    fn block(&self, labels: Vec<String>, mut stack: Vec<Formula>) -> (Vec<Formula>, Option<Fault>) {
        for (i, label) in labels.iter().enumerate() {
            if let Some(hyp) = self.hypotheses.get(label) {
                stack.push(hyp.clone());
                continue;
            }
            let Some((hyps, conclusion)) = self.rules.get(label) else {
                return (stack, Some((i, "invisible_reference", vec![], vec![])));
            };
            let Some(start) = stack.len().checked_sub(hyps.len()) else {
                return (stack, Some((i, "stack_underflow", vec![], vec![])));
            };
            let mut bindings = HashMap::new();
            for ((floating, expr), actual) in hyps.iter().zip(&stack[start..]) {
                if *floating {
                    if actual.first() != expr.first() {
                        let fault = (
                            i,
                            "floating_type",
                            expr[..1].to_vec(),
                            actual.iter().take(1).cloned().collect(),
                        );
                        return (stack, Some(fault));
                    }
                    bindings.insert(expr[1].as_str(), &actual[1..]);
                }
            }
            for ((floating, expr), actual) in hyps.iter().zip(&stack[start..]) {
                if !floating {
                    let expected = substitute(expr, &bindings);
                    if expected != *actual {
                        let fault = (i, "essential_mismatch", expected, actual.clone());
                        return (stack, Some(fault));
                    }
                }
            }
            let result = substitute(conclusion, &bindings);
            stack.truncate(start);
            stack.push(result);
        }
        (stack, None)
    }
}

// Protocol, semantics and build version travel with the loaded binary.
// Advertise complete batches only. Absence is resolved before execution.
#[pyfunction]
fn kernel_info() -> (u32, u32, &'static str, Vec<&'static str>) {
    let features = vec![
        "packed",
        #[cfg(feature = "review")]
        "review",
        #[cfg(feature = "review")]
        "resident",
    ];
    #[cfg(feature = "kernel")]
    let features = {
        let mut all = features;
        all.extend([
            "review-input",
            "frontend",
            "units",
            "link",
            "calls",
            "edits",
            "replay",
        ]);
        all
    };
    (1, 1, env!("CARGO_PKG_VERSION"), features)
}

#[pymodule]
fn skfd_rpn_experiment(module: &Bound<'_, PyModule>) -> PyResult<()> {
    #[cfg(feature = "review")]
    skfd_analysis_baseline::register_review(module)?;
    #[cfg(feature = "kernel")]
    skfd_analysis_baseline::register_kernel(module)?;
    module.add_function(wrap_pyfunction!(kernel_info, module)?)?;
    module.add_class::<packed::PackedKernel>()?;
    module.add_class::<Kernel>()
}
