//! Private, batch-only operations adapter. No additions to register_review.
use super::replay::Replay;
use crate::frontend::bridge::traverse;
use crate::operations;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::collections::HashMap;

#[pyfunction]
fn check_native<'py>(
    py: Python<'py>,
    entry: &Bound<'py, PyBytes>,
    policy: Py<PyAny>,
    audit: bool,
) -> PyResult<([u64; 7], Bound<'py, PyBytes>)> {
    let bytes = entry.as_bytes().to_vec();
    let result = py.detach(|| -> PyResult<_> {
        let mut replay = Replay::new(audit).map_err(PyValueError::new_err)?;
        traverse(bytes, policy, |i, event| replay.event(i, event))?
            .map_err(|e| PyValueError::new_err(format!("{e:?}")))?;
        replay.finish().map_err(PyValueError::new_err)
    })?;
    match result {
        Ok(r) => Ok((r.counts, PyBytes::new(py, r.projection.as_bytes()))),
        Err(e) => Err(PyValueError::new_err((
            "rejected",
            e.target,
            e.code,
            e.offset,
            e.rule,
            e.expected,
            e.actual,
            (e.file, e.site.start, e.site.end, e.site.line),
        ))),
    }
}

// Python already resolved package aliases, visibility and the implicit slots.
// None marks a hypothesis. A missing code denotes an ordinary proof.
type Input = (Vec<Option<String>>, Option<Vec<String>>);
type Counts = Vec<(String, usize)>;
#[pyfunction]
fn count_calls(py: Python<'_>, batch: Vec<Input>) -> PyResult<Vec<Counts>> {
    py.detach(|| {
        let mut result = Vec::with_capacity(batch.len());
        for (index, (slots, code)) in batch.iter().enumerate() {
            let mut calls = Counts::new();
            let mut positions = HashMap::new();
            let parts = code
                .as_ref()
                .map(|chunks| chunks.iter().map(String::as_str).collect::<Vec<_>>());
            operations::named(parts.as_deref(), slots.len(), |i| {
                if let Some(label) = &slots[i] {
                    let pos = *positions.entry(label.as_str()).or_insert_with(|| {
                        calls.push((label.clone(), 0));
                        calls.len() - 1
                    });
                    calls[pos].1 += 1;
                }
            })
            .map_err(|err| PyValueError::new_err((index, err.reason, err.offset)))?;
            result.push(calls);
        }
        Ok(result)
    })
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<super::edit::EditMachine>()?;
    m.add_function(wrap_pyfunction!(check_native, m)?)?;
    m.add_function(wrap_pyfunction!(count_calls, m)?)
}
