use super::{from_lir, Definition, Image, InputUnit, Native};
use crate::frontend::bridge::traverse;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

fn pack(py: Python<'_>, image: Image) -> PyResult<Bound<'_, PyBytes>> {
    let layout = py
        .detach(|| image.layout())
        .map_err(PyValueError::new_err)?;
    PyBytes::new_with(py, layout.size().map_err(PyValueError::new_err)?, |buf| {
        py.detach(|| layout.write(buf))?;
        Ok(())
    })
}

#[pyfunction]
fn native_unit<'py>(
    py: Python<'py>,
    entry: &Bound<'py, PyBytes>,
    policy: Py<PyAny>,
    name: String,
    kind: u32,
) -> PyResult<Bound<'py, PyBytes>> {
    let raw = entry.as_bytes().to_vec();
    let image = py.detach(|| -> PyResult<Image> {
        let mut unit = Native::new(name, kind).map_err(PyValueError::new_err)?;
        traverse(raw, policy, |file, event| unit.event(file, event))?
            .map_err(|e| PyValueError::new_err(format!("{e:?}")))?;
        unit.finish().map_err(PyValueError::new_err)
    })?;
    pack(py, image)
}

#[pyfunction]
fn lir_units(
    py: Python<'_>,
    defs: Vec<Definition>,
    units: Vec<InputUnit>,
) -> PyResult<Bound<'_, PyBytes>> {
    let image = py
        .detach(|| from_lir(defs, units))
        .map_err(PyValueError::new_err)?;
    pack(py, image)
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(native_unit, m)?)?;
    m.add_function(wrap_pyfunction!(lir_units, m)?)
}
