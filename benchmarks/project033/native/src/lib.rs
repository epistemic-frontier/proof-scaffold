//! Local review with independent full and single-writer resident requests.
#[cfg(feature = "rpn")]
pub mod evaluate;
#[cfg(feature = "frontend")]
pub mod frontend;
mod lexer;
mod operations;
mod rows;
#[cfg(feature = "unit")]
pub mod unit;
use rows::Rows;
mod output;
mod parse;
pub use parse::resident::{Session, Stats};
mod review;

pub use lexer::Note;
mod queries;
use std::borrow::Cow;
use std::collections::HashMap;
use std::path::Path;
use std::time::{Duration, Instant};

pub type Symbol = u32;
pub type Row = usize;

#[derive(Default)]
pub struct Names<'a> {
    index: HashMap<&'a str, Symbol>,
    pool: Vec<&'a str>,
}
impl<'a> Names<'a> {
    fn intern(&mut self, s: &'a str) -> Symbol {
        *self.index.entry(s).or_insert_with(|| {
            let n = u32::try_from(self.pool.len()).expect("input size bound");
            self.pool.push(s);
            n
        })
    }
    pub fn get(&self, s: &str) -> Option<Symbol> {
        self.index.get(s).copied()
    }
    pub fn text(&self, id: Symbol) -> &'a str {
        self.pool[id as usize]
    }
}

#[derive(Default, PartialEq, Eq)]
pub struct Hypothesis {
    pub label: Symbol,
    pub kind: &'static str,
    pub formula: Vec<Symbol>,
}

#[derive(Default)]
pub struct Contract {
    pub hypotheses: Vec<Row>,
    pub disjoint: Vec<(Symbol, Symbol)>,
}

#[derive(Default)]
pub struct Proof {
    pub compressed: bool,
    pub references: Vec<Symbol>,
    calls: Box<[(Row, usize)]>,
}

#[derive(Default)]
pub struct Declaration<'a> {
    pub line: usize,
    pub label: Symbol,
    pub kind: &'static str,
    pub formula: Vec<Symbol>,
    pub owner: Option<Row>,
    pub note: Note<'a>,
    pub contract: Option<Contract>,
    pub earlier: Option<Row>,
    pub proof: Option<Proof>,
}

pub struct Issue {
    pub line: usize,
    pub code: &'static str,
    pub message: String,
}

#[derive(Default)]
pub struct Snapshot<'a> {
    names: Names<'a>,
    declarations: Rows<Declaration<'a>>,
    hypotheses: Rows<Hypothesis>,
    owners: Vec<String>,
    constants: HashMap<Symbol, (Row, usize)>,
    labels: Vec<u32>,
    issues: Vec<Issue>,
    unavailable_calls: Option<String>,
}

impl<'a> Snapshot<'a> {
    fn name(&self, row: Row) -> &'a str {
        self.names.text(self.declarations[row].label)
    }
    // Queries include closed essential hypotheses. Parser activity is separate.
    fn record_label(&mut self, symbol: Symbol) {
        let i = symbol as usize;
        if i >= self.labels.len() {
            self.labels.resize(i + 1, u32::MAX);
        }
        self.labels[i] = self.declarations.len() as u32;
    }
    fn label_row(&self, symbol: Symbol) -> Option<Row> {
        let row = *self.labels.get(symbol as usize)?;
        (row != u32::MAX).then_some(row as Row)
    }
    fn assertion(&self, name: &str) -> Option<Row> {
        let row = self.label_row(self.names.get(name)?)?;
        (self.declarations[row].kind != "$e").then_some(row)
    }
}

pub struct Run {
    pub bytes: String,
    pub status: i32,
    pub stages: [Duration; 5],
}

// Windows canonicalization adds an extended-length prefix. Keep it for
// filesystem operations but spell regular drive and UNC paths as Path.resolve()
// does in Python JSON diagnostics.
fn report_path(path: &Path) -> Result<std::borrow::Cow<'_, str>, String> {
    let name = path.to_str().ok_or("non-UTF-8 path")?;
    #[cfg(windows)]
    {
        if let Some(rest) = name.strip_prefix(r"\\?\UNC\") {
            return Ok(format!(r"\\{rest}").into());
        }
        if let Some(drive) = name.strip_prefix(r"\\?\") {
            if drive.as_bytes().get(1) == Some(&b':') {
                return Ok(drive.into());
            }
        }
    }
    Ok(name.into())
}

pub fn run(path: &Path, targets: &[String], audit: bool) -> Result<Run, String> {
    let start = Instant::now();
    let path = path.canonicalize().map_err(|e| e.to_string())?;
    let name = report_path(&path)?;
    let file = name.as_ref();
    let text = std::fs::read_to_string(&path).map_err(|e| e.to_string())?;
    run_input(file, Cow::Owned(text), targets, audit, start)
}

fn run_input(
    file: &str,
    mut text: Cow<'_, str>,
    targets: &[String],
    audit: bool,
    start: Instant,
) -> Result<Run, String> {
    if text.contains('\r') {
        text = Cow::Owned(text.replace("\r\n", "\n").replace('\r', "\n"));
    }
    let loaded = Instant::now();
    let facts = analyze(file, &text)?;
    let parsed = Instant::now();
    let status = i32::from(!facts.issues.is_empty());
    let report = (!audit && status == 0).then(|| review::review(&facts, targets));
    let reviewed = Instant::now();
    let bytes = if audit {
        if status != 0 || facts.unavailable_calls.is_some() {
            return Err("cannot export incomplete facts".into());
        }
        output::audit(&facts)
    } else {
        output::report(file, &facts, report.as_ref())
    };
    let emitted = Instant::now();
    drop((facts, report));
    drop(text);
    let stages = [
        loaded - start,
        parsed - loaded,
        reviewed - parsed,
        emitted - reviewed,
        emitted.elapsed(),
    ];
    Ok(Run {
        bytes,
        status,
        stages,
    })
}

pub fn analyze<'a>(file: &str, text: &'a str) -> Result<Snapshot<'a>, String> {
    if text.len() > u32::MAX as usize {
        return Err("input exceeds 32-bit local symbol bound".into());
    }
    parse::collect(file, text)
}

#[cfg(all(feature = "python", feature = "operations"))]
pub use binding::register_kernel;
#[cfg(feature = "python")]
pub use binding::register_review;

#[cfg(feature = "python")]
mod binding {
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::PyBytes;

    // No Python values or callbacks in the detached traversal.
    #[pyfunction]
    fn lint<'py>(
        py: Python<'py>,
        path: String,
        targets: Vec<String>,
    ) -> PyResult<(i32, Bound<'py, PyBytes>, Vec<f64>)> {
        let run = py
            .detach(|| super::run(std::path::Path::new(&path), &targets, false))
            .map_err(PyValueError::new_err)?;
        Ok((
            run.status,
            PyBytes::new(py, run.bytes.as_bytes()),
            run.stages.iter().map(|t| t.as_secs_f64()).collect(),
        ))
    }

    // None is exclusively a preflight request for the Python resolver.
    // Once parsing starts, never turn an execution error into a retry.
    #[cfg(feature = "operations")]
    #[pyfunction]
    fn lint_input<'py>(
        py: Python<'py>,
        file: &str,
        source: &str,
        targets: Vec<String>,
    ) -> PyResult<Option<(i32, Bound<'py, PyBytes>)>> {
        let result = py
            .detach(|| {
                if source.contains("$[") {
                    let mut comment = false;
                    for token in source.split_whitespace() {
                        match token {
                            "$(" => comment = true,
                            "$)" => comment = false,
                            "$[" if !comment => return Ok(None),
                            _ => {}
                        }
                    }
                }
                super::run_input(
                    file,
                    source.into(),
                    &targets,
                    false,
                    std::time::Instant::now(),
                )
                .map(Some)
            })
            .map_err(PyValueError::new_err)?;
        Ok(result.map(|r| (r.status, PyBytes::new(py, r.bytes.as_bytes()))))
    }

    // A costly but useful oracle for exercising the unchanged Python rule plan.
    #[pyfunction]
    fn export_facts(py: Python<'_>, path: String) -> PyResult<(Bound<'_, PyBytes>, Vec<f64>)> {
        let run = py
            .detach(|| super::run(std::path::Path::new(&path), &[], true))
            .map_err(PyValueError::new_err)?;
        Ok((
            PyBytes::new(py, run.bytes.as_bytes()),
            run.stages.iter().map(|t| t.as_secs_f64()).collect(),
        ))
    }

    /// Single-writer, one accepted input at a time. The Python caller receives
    /// the same report bytes as lint(), never handles to revision-local rows.
    #[pyclass]
    #[derive(Default)]
    struct Resident {
        session: super::Session,
    }

    #[pymethods]
    impl Resident {
        #[new]
        fn new() -> Self {
            Self::default()
        }

        fn lint<'py>(
            &mut self,
            py: Python<'py>,
            path: String,
            targets: Vec<String>,
        ) -> PyResult<(i32, Bound<'py, PyBytes>, Vec<f64>)> {
            let (result, _) = py
                .detach(|| self.session.lint(std::path::Path::new(&path), &targets))
                .map_err(PyValueError::new_err)?;
            Ok((
                result.status,
                PyBytes::new(py, result.bytes.as_bytes()),
                result.stages.iter().map(|t| t.as_secs_f64()).collect(),
            ))
        }
    }

    /// Register the two review entry points in the companion extension.
    /// Keep full fact export confined to the separate benchmark module.
    pub fn register_review(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add_class::<Resident>()?;
        m.add_function(wrap_pyfunction!(lint, m)?)
    }

    fn register_features(m: &Bound<'_, PyModule>) -> PyResult<()> {
        let _ = m;
        #[cfg(feature = "frontend")]
        crate::frontend::bridge::register(m)?;
        #[cfg(feature = "unit")]
        crate::unit::bridge::register(m)?;
        #[cfg(feature = "link")]
        crate::unit::link::bridge::register(m)?;
        #[cfg(feature = "operations")]
        crate::unit::ops_bridge::register(m)?;
        #[cfg(feature = "operations")]
        m.add_function(wrap_pyfunction!(lint_input, m)?)?;
        Ok(())
    }

    #[cfg(feature = "operations")]
    pub fn register_kernel(m: &Bound<'_, PyModule>) -> PyResult<()> {
        register_features(m)
    }

    #[pymodule]
    fn skfd_analysis_baseline(m: &Bound<'_, PyModule>) -> PyResult<()> {
        register_review(m)?;
        register_features(m)?;
        m.add_function(wrap_pyfunction!(export_facts, m)?)
    }
}
