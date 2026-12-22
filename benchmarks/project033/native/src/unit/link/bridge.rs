use super::*;
use crate::frontend::bridge::traverse;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

fn failure(error: Error) -> PyErr {
    let (tag, site, values) = match error {
        Error::Cycle(site, path) => ("cycle", site, path),
        Error::Foundation(site, unit, owner) => ("foundation", site, vec![unit, owner]),
        Error::Unit(msg) => ("unit", NONE, vec![msg]),
        Error::Compression(site, msg) => ("compression", site, vec![msg]),
        Error::Decode(site, msg) => ("decode", site, vec![msg]),
    };
    PyValueError::new_err((tag, site, values))
}

fn package(linked: Result<Linked, Error>) -> PyResult<Vec<u8>> {
    linked
        .map_err(failure)?
        .pack()
        .map_err(PyValueError::new_err)
}

#[pyfunction]
fn link_units<'py>(
    py: Python<'py>,
    defs: Vec<Definition>,
    units: Vec<InputUnit>,
    compressed: bool,
) -> PyResult<Bound<'py, PyBytes>> {
    let out = py.detach(|| package(link(defs, units, compressed)))?;
    Ok(PyBytes::new(py, &out))
}

#[pyfunction]
fn link_native<'py>(
    py: Python<'py>,
    entry: &Bound<'py, PyBytes>,
    policy: Py<PyAny>,
    name: String,
    kind: u32,
    compressed: bool,
) -> PyResult<Bound<'py, PyBytes>> {
    let raw = entry.as_bytes().to_vec();
    let out = py.detach(|| -> PyResult<Vec<u8>> {
        let mut unit = Native::new(name, kind).map_err(PyValueError::new_err)?;
        traverse(raw, policy, |file, event| unit.event(file, event))?
            .map_err(|e| PyValueError::new_err(format!("{e:?}")))?;
        package(single(unit, compressed))
    })?;
    Ok(PyBytes::new(py, &out))
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(link_units, m)?)?;
    m.add_function(wrap_pyfunction!(link_native, m)?)
}
