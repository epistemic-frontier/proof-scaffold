//! Private benchmark binding. Valid non-audit requests only cross back into Python
//! for include resolution. The audit sink feeds hashlib in batches, keeping
//! all intermediate states private until the traversal has succeeded.
use super::{walk_with_decoder, Counts, Event, Failure, Input, Span, Token};
use pyo3::exceptions::{PyUnicodeDecodeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

#[derive(Default)]
struct Audit {
    semantics: Vec<u8>,
    positions: Vec<u8>,
    current: usize,
    hashes: Vec<Py<PyAny>>,
    failure: Option<PyErr>,
}

fn push(dst: &mut Vec<u8>, n: u32) {
    dst.extend_from_slice(&n.to_le_bytes());
}

fn field(dst: &mut Vec<u8>, s: &str) {
    push(dst, s.len() as u32);
    dst.extend_from_slice(s.as_bytes());
}

fn words(dst: &mut Vec<u8>, tokens: &[Token<'_>]) {
    push(dst, tokens.len() as u32);
    for word in tokens {
        push(dst, word.site.line);
        field(dst, word.text);
    }
}

impl Audit {
    fn flush(&mut self, positions: bool) {
        if self.failure.is_some() {
            return;
        }
        let (index, buf) = if positions {
            (1 + self.current, &mut self.positions)
        } else {
            (0, &mut self.semantics)
        };
        if buf.is_empty() {
            return;
        }
        self.failure = Python::attach(|py| -> PyResult<()> {
            while self.hashes.len() <= index {
                self.hashes
                    .push(py.import("hashlib")?.call_method0("sha256")?.unbind());
            }
            self.hashes[index]
                .bind(py)
                .call_method1("update", (PyBytes::new(py, buf),))?;
            Ok(())
        })
        .err();
        buf.clear();
    }

    fn finish(mut self, py: Python<'_>, files: usize) -> PyResult<(String, Vec<String>)> {
        self.flush(false);
        self.flush(true);
        if let Some(err) = self.failure {
            return Err(err);
        }
        while self.hashes.len() <= files {
            self.hashes
                .push(py.import("hashlib")?.call_method0("sha256")?.unbind());
        }
        let mut values = self
            .hashes
            .iter()
            .map(|h| h.bind(py).call_method0("hexdigest")?.extract::<String>());
        let first = values.next().unwrap()?;
        Ok((first, values.collect::<PyResult<_>>()?))
    }

    fn record(&mut self, file: usize, event: Event<'_>) {
        const LIMIT: usize = 1 << 20;
        if self.failure.is_some() {
            return;
        }
        let out = &mut self.semantics;
        match event {
            Event::Word(w) => {
                if file != self.current || self.positions.len() >= LIMIT {
                    self.flush(true);
                    self.current = file;
                }
                for v in [w.site.start, w.site.end, w.site.line] {
                    push(&mut self.positions, v);
                }
                return;
            }
            Event::Comment {
                leading: true,
                words: items,
                ..
            } => {
                out.push(b'C');
                push(out, file as u32);
                words(out, items);
            }
            Event::Comment { .. } => {}
            Event::Include {
                site,
                name,
                child,
                reused,
            } => {
                out.push(b'I');
                for n in [file as u32, site.line, child as u32, u32::from(reused)] {
                    push(out, n);
                }
                field(out, name.text);
            }
            Event::Statement {
                site,
                label,
                op,
                body,
                description,
            } => {
                if matches!(op.text, "$a" | "$p") {
                    out.push(b'D');
                    words(out, description.map_or(&[], |(_, words)| words));
                }
                out.push(b'S');
                push(out, file as u32);
                push(out, site.line);
                field(out, label.map_or("", |v| v.text));
                field(out, op.text);
                // Body tokens never contain ASCII spaces. Frame the joined bytes
                // by length so embedded controls cannot create a second row.
                let start = out.len();
                push(out, 0);
                for (i, w) in body.iter().enumerate() {
                    if i != 0 {
                        out.push(b' ');
                    }
                    out.extend_from_slice(w.text.as_bytes());
                }
                let count = (out.len() - start - 4) as u32;
                out[start..start + 4].copy_from_slice(&count.to_le_bytes());
            }
        }
        if out.len() >= LIMIT {
            self.flush(false);
        }
    }
}

type Place = (usize, u32, u32, u32);
fn place(file: usize, site: Span) -> Place {
    (file, site.start, site.end, site.line)
}

type Fault = (String, Place, Vec<Place>);
fn fault(e: Failure) -> Fault {
    (
        e.issue.code.to_owned(),
        place(e.issue.file, e.issue.site),
        e.chain
            .into_iter()
            .map(|(file, site)| place(file, site))
            .collect(),
    )
}

fn request(
    policy: &Py<PyAny>,
    parent: usize,
    line: u32,
    name: &str,
    next: &mut usize,
) -> PyResult<Input> {
    Python::attach(|py| {
        let response = policy.bind(py).call1((parent, line, name))?;
        let (kind, id, bytes): (String, usize, Bound<'_, PyBytes>) = response.extract()?;
        Ok(match kind.as_str() {
            "new" if id == *next => {
                *next += 1;
                Input::New(bytes.as_bytes().to_vec())
            }
            "new" => return Err(PyValueError::new_err("nonconsecutive file id")),
            "known" => Input::Known(id),
            "missing" => Input::Denied("missing"),
            "absolute" => Input::Denied("absolute"),
            "outside" => Input::Denied("outside"),
            _ => return Err(PyValueError::new_err("unknown file-plan response")),
        })
    })
}

/// Invalid inputs only. Preserve the host's actual read-ahead without
/// hard-coding a buffer size or rereading a path. Empty newline preserves CRLF.
fn visible_prefix(raw: &[u8]) -> PyResult<usize> {
    Python::attach(|py| {
        let io = py.import("io")?;
        let bytes = io.getattr("BytesIO")?.call1((PyBytes::new(py, raw),))?;
        let stream = io
            .getattr("TextIOWrapper")?
            .call1((bytes, "utf-8", "strict", ""))?;
        let mut visible = 0;
        loop {
            match stream.call_method0("readline") {
                Ok(line) => {
                    let text = line.extract::<String>()?;
                    if text.is_empty() {
                        return Err(PyValueError::new_err("decoder accepted invalid bytes"));
                    }
                    visible += text.len();
                }
                Err(e) if e.is_instance_of::<PyUnicodeDecodeError>(py) => return Ok(visible),
                Err(e) => return Err(e),
            }
        }
    })
}

pub(crate) fn traverse(
    raw: Vec<u8>,
    policy: Py<PyAny>,
    sink: impl FnMut(usize, Event<'_>),
) -> PyResult<Result<Counts, Failure>> {
    let mut failure = None;
    let mut next = 1;
    let resolver = |parent: usize, site: Span, name: &str| {
        request(&policy, parent, site.line, name, &mut next).unwrap_or_else(|err| {
            failure = Some(err);
            Input::Denied("policy")
        })
    };
    let mut decoder_error = None;
    let visible = |bytes: &[u8]| {
        visible_prefix(bytes).unwrap_or_else(|err| {
            decoder_error = Some(err);
            0
        })
    };
    let result = walk_with_decoder(raw, visible, resolver, sink);
    failure.or(decoder_error).map_or(Ok(result), Err)
}

/// One fixed-width allocation per traversal. File-local offsets survive remapping.
/// The count from the first walk is a capacity hint AND a publication constraint.
#[pyfunction]
fn index_frontend<'py>(
    py: Python<'py>,
    entry: &Bound<'py, PyBytes>,
    policy: Py<PyAny>,
    count: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    const WIDTH: usize = 8 * 4;
    let size = count
        .checked_mul(WIDTH)
        .filter(|n| *n <= isize::MAX as usize)
        .ok_or_else(|| PyValueError::new_err("statement index too large"))?;
    let raw = entry.as_bytes().to_vec();
    PyBytes::new_with(py, size, |rows| {
        let result = py.detach(|| {
            let mut chunks = rows.chunks_exact_mut(WIDTH);
            traverse(raw, policy, |id, event| {
                if let Event::Statement {
                    site,
                    label,
                    op,
                    description,
                    ..
                } = event
                {
                    let Some(row) = chunks.next() else { return };
                    let (lo, hi) = description.map_or((0, 0), |(span, _)| (span.start, span.end));
                    let fields = [
                        id as u32,
                        site.start,
                        site.end,
                        site.line,
                        label.map_or(0, |w| w.site.end),
                        op.site.start,
                        lo,
                        hi,
                    ];
                    for (slot, word) in row.chunks_exact_mut(4).zip(fields) {
                        slot.copy_from_slice(&word.to_le_bytes());
                    }
                }
            })
        })?;
        let counts = result.map_err(|e| PyValueError::new_err(fault(e)))?;
        if counts.statements != count || counts.files > u32::MAX as usize {
            return Err(PyValueError::new_err("statement index shape mismatch"));
        }
        Ok(())
    })
}

type Answer = (
    Option<Fault>,
    (usize, usize, usize, usize, usize),
    String,
    Vec<String>,
);

#[pyfunction]
fn frontend<'py>(
    py: Python<'py>,
    entry: &Bound<'py, PyBytes>,
    policy: Py<PyAny>,
    audit: bool,
) -> PyResult<Answer> {
    let raw = entry.as_bytes().to_vec();
    let mut trace = Audit::default();
    let result = py.detach(|| {
        if audit {
            traverse(raw, policy, |id, event| trace.record(id, event))
        } else {
            traverse(raw, policy, |_, _| {})
        }
    })?;
    match result {
        Err(e) => Ok((Some(fault(e)), (0, 0, 0, 0, 0), String::new(), vec![])),
        Ok(c) => {
            let (digest, positions) = if audit {
                trace.finish(py, c.files)?
            } else {
                (String::new(), vec![])
            };
            Ok((
                None,
                (c.files, c.statements, c.includes, c.repeats, c.peak_depth),
                digest,
                positions,
            ))
        }
    }
}

pub(crate) fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(index_frontend, m)?)?;
    m.add_function(wrap_pyfunction!(project_frontend, m)?)?;
    m.add_function(wrap_pyfunction!(frontend, m)?)
}

/// R18/R3 oracle, separate from the count-only and positional audit paths.
#[pyfunction]
fn project_frontend<'py>(
    py: Python<'py>,
    path: &str,
    entry: &Bound<'py, PyBytes>,
) -> PyResult<(String, Bound<'py, PyBytes>)> {
    let input = entry.as_bytes();
    let (rows, report) = py
        .detach(|| -> Result<_, String> {
            let text = std::str::from_utf8(input).map_err(|e| e.to_string())?;
            // Only the legacy Note view needs normalized newlines. The source
            // position audit always uses the original input.
            let normalized;
            let text = if text.contains('\r') {
                normalized = text.replace("\r\n", "\n").replace('\r', "\n");
                normalized.as_str()
            } else {
                text
            };
            let db = crate::parse::projection::collect(text)?;
            let review = crate::review::review(&db, &[]);
            Ok((
                crate::output::audit(&db),
                crate::output::report(path, &db, Some(&review)),
            ))
        })
        .map_err(PyValueError::new_err)?;
    let digest = py.import("hashlib")?.call_method0("sha256")?;
    for chunk in rows.as_bytes().chunks(1 << 20) {
        digest.call_method1("update", (PyBytes::new(py, chunk),))?;
    }
    Ok((
        digest.call_method0("hexdigest")?.extract()?,
        PyBytes::new(py, report.as_bytes()),
    ))
}
