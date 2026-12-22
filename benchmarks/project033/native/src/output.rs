//! Explicit wire order and escaping match R17 json.dumps, including the final newline.
use crate::review::{Report, Site};
use crate::{Snapshot, Symbol};
use std::fmt::Write;

pub(crate) fn string(s: &mut String, text: &str) {
    s.push('"');
    if text
        .bytes()
        .all(|b| matches!(b, 32..=126) && b != b'"' && b != b'\\')
    {
        s.push_str(text);
    } else {
        for c in text.encode_utf16() {
            match c {
                8 => s.push_str("\\b"),
                9 => s.push_str("\\t"),
                10 => s.push_str("\\n"),
                12 => s.push_str("\\f"),
                13 => s.push_str("\\r"),
                34 => s.push_str("\\\""),
                92 => s.push_str("\\\\"),
                32..=126 => s.push(c as u8 as char),
                _ => write!(s, "\\u{c:04x}").unwrap(),
            }
        }
    }
    s.push('"');
}
fn comma(s: &mut String, i: usize) {
    if i != 0 {
        s.push_str(", ");
    }
}
pub(crate) fn list<T>(
    s: &mut String,
    rows: impl IntoIterator<Item = T>,
    mut field: impl FnMut(&mut String, T),
) {
    s.push('[');
    for (i, x) in rows.into_iter().enumerate() {
        comma(s, i);
        field(s, x);
    }
    s.push(']');
}
fn symbols(s: &mut String, f: &Snapshot<'_>, ids: &[Symbol]) {
    list(s, ids, |s, &id| string(s, f.names.text(id)));
}

// Output-intensive, opt-in differential oracle. No audit rows in a timed review.
pub fn audit(f: &Snapshot<'_>) -> String {
    let mut out = String::new();
    let s = &mut out;
    let mut constants: Vec<_> = f.constants.iter().collect();
    constants.sort_unstable_by_key(|&(&id, _)| f.names.text(id));
    for (&id, &(owner, line)) in constants {
        s.push_str("[\"C\", ");
        string(s, f.names.text(id));
        s.push_str(", ");
        string(s, &f.owners[owner]);
        writeln!(s, ", {line}]").unwrap();
    }
    for (row, d) in f.declarations.iter().enumerate() {
        let name = f.name(row);
        write!(s, "[\"D\", {}, ", d.line).unwrap();
        string(s, name);
        s.push_str(", ");
        string(s, d.kind);
        s.push_str(", ");
        symbols(s, f, &d.formula);
        s.push_str(", ");
        if let Some(owner) = d.owner {
            string(s, &f.owners[owner]);
        } else {
            s.push_str("null");
        }
        s.push_str("]\n");
        let Some(c) = &d.contract else { continue };
        let (mut first, mut prev) = (0, 0);
        let mut text = String::new();
        for (line, word) in d.note.words() {
            if prev == 0 {
                first = line;
            } else if prev == line {
                text.push(' ');
            } else {
                for _ in prev..line {
                    text.push('\n');
                }
            }
            text.push_str(word);
            prev = line;
        }
        s.push_str("[\"N\", ");
        string(s, name);
        write!(s, ", {first}, ").unwrap();
        string(s, &text);
        s.push_str("]\n");
        s.push_str("[\"F\", ");
        string(s, name);
        s.push_str(", ");
        list(s, &c.hypotheses, |s, &id| {
            let h = &f.hypotheses[id];
            s.push('[');
            string(s, h.kind);
            s.push_str(", ");
            string(s, f.names.text(h.label));
            s.push_str(", ");
            symbols(s, f, &h.formula);
            s.push(']');
        });
        s.push_str(", ");
        list(s, &c.disjoint, |s, &(x, y)| symbols(s, f, &[x, y]));
        s.push_str(", ");
        if let Some(id) = d.earlier {
            string(s, f.name(id));
        } else {
            s.push_str("null");
        }
        s.push_str("]\n");
        if let Some(p) = &d.proof {
            s.push_str("[\"P\", ");
            string(s, name);
            write!(s, ", {}, ", p.compressed).unwrap();
            symbols(s, f, &p.references);
            s.push_str(", ");
            list(s, &p.calls, |s, &(to, n)| {
                s.push('[');
                string(s, f.name(to));
                write!(s, ", {n}]").unwrap();
            });
            s.push_str("]\n");
        }
    }
    out
}

fn location(s: &mut String, path: &str, line: usize) {
    s.push_str("{\"path\": ");
    string(s, path);
    write!(s, ", \"line\": {line}").unwrap();
}
fn site(s: &mut String, path: &str, line: usize, name: &str) {
    location(s, path, line);
    s.push_str(", \"label\": ");
    string(s, name);
}
fn issue(s: &mut String, code: &str, message: &str) {
    s.push_str(", \"code\": ");
    string(s, code);
    s.push_str(", \"message\": ");
    string(s, message);
}

fn usage(s: &mut String, f: &Snapshot<'_>, r: &Report) {
    if r.targets.is_empty() {
        s.push_str("null");
        return;
    }
    s.push_str("{\"targets\": ");
    list(s, &r.targets, |s, t| {
        s.push_str("{\"label\": ");
        string(s, f.name(t.row));
        write!(
            s,
            ", \"theorems\": {}, \"axiomatic_statements\": {}, \"additional\": {}}}",
            t.proofs, t.axioms, t.additional
        )
        .unwrap();
    });
    s.push_str(", \"callers\": {");
    for (k, (row, _)) in f
        .declarations
        .iter()
        .enumerate()
        .filter(|(_, d)| d.kind != "$e")
        .enumerate()
    {
        comma(s, k);
        string(s, f.name(row));
        s.push_str(": {");
        for (i, &(caller, n)) in r.incoming[row].iter().enumerate() {
            comma(s, i);
            string(s, f.name(caller));
            write!(s, ": {n}").unwrap();
        }
        s.push('}');
    }
    s.push_str("}}");
}

pub fn report(path: &str, f: &Snapshot<'_>, report: Option<&Report>) -> String {
    let mut out = String::new();
    let s = &mut out;
    write!(
        s,
        "{{\"ok\": {}, \"files\": 1, \"changed\": [], \"diagnostics\": ",
        f.issues.is_empty()
    )
    .unwrap();
    list(s, &f.issues, |s, x| {
        location(s, path, x.line);
        issue(s, x.code, &x.message);
        s.push('}');
    });
    s.push_str(", \"review\": [");
    if let Some(r) = report {
        s.push_str("{\"entry\": ");
        string(s, path);
        s.push_str(", \"imports\": {}, \"compared_imports\": [], \"skipped\": {");
        for (i, (code, why)) in r.skipped.iter().enumerate() {
            comma(s, i);
            string(s, code);
            s.push_str(": ");
            string(s, why);
        }
        write!(
            s,
            "}}, \"theorems\": {}, \"axiomatic_statements\": ",
            r.theorems
        )
        .unwrap();
        list(
            s,
            f.declarations.iter().filter(|d| d.kind == "$a"),
            |s, d| {
                site(s, path, d.line, f.names.text(d.label));
                s.push('}');
            },
        );
        s.push_str(", \"findings\": ");
        list(s, &r.findings, |s, x| {
            site(s, path, x.line, f.name(x.label));
            issue(s, x.code, &x.message);
            s.push_str(", \"related\": ");
            match x.related {
                None => s.push_str("null"),
                Some(related) => {
                    match related {
                        Site::Local(row) => site(s, path, f.declarations[row].line, f.name(row)),
                        Site::Constant(token, line) => site(s, path, line, f.names.text(token)),
                    }
                    s.push('}');
                }
            }
            s.push('}');
        });
        s.push_str(", \"usage\": ");
        usage(s, f, r);
        s.push('}');
    }
    s.push_str("]}\n");
    out
}
