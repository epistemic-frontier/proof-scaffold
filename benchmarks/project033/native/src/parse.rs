#[cfg(all(feature = "frontend", any(test, feature = "python")))]
pub(crate) mod projection;
pub(crate) mod resident;
use crate::lexer::{Lexer, Note};
use crate::{Contract, Declaration, Hypothesis, Issue, Proof, Row, Snapshot, Symbol};
use std::collections::HashMap;

#[derive(Default)]
struct Scope {
    line: usize,
    hypotheses: Vec<Row>,
    groups: Vec<Vec<Symbol>>,
}

// Symbols are dense within a session. "Closed" still forbids redeclaration.
// The source length bound is stricter than the number of declaration rows.
#[derive(Clone, Copy, Default, PartialEq, Eq)]
enum Binding {
    #[default]
    Fresh,
    Closed,
    Hypothesis,
    Assertion(u32),
}

#[derive(Default)]
struct Bindings(Vec<Binding>);

impl Bindings {
    fn get(&self, id: Symbol) -> Binding {
        self.0.get(id as usize).copied().unwrap_or_default()
    }

    fn set(&mut self, id: Symbol, value: Binding) -> Binding {
        let i = id as usize;
        if i >= self.0.len() {
            self.0.resize(i + 1, Binding::Fresh);
        }
        std::mem::replace(&mut self.0[i], value)
    }
}

#[derive(Default)]
struct State<'a> {
    #[cfg(feature = "sections")]
    times: [std::time::Duration; 6],
    facts: Snapshot<'a>,
    scopes: Vec<Scope>,
    bindings: Bindings,
    floats: HashMap<Symbol, Vec<Row>>,
    essentials: Vec<Row>,
    positions: Vec<usize>,
    line: usize,
}

impl State<'_> {
    fn issue(&mut self, code: &'static str, message: impl Into<String>) {
        self.facts.issues.push(Issue {
            line: self.line,
            code,
            message: message.into(),
        });
    }
    fn close(&mut self) {
        if self.scopes.len() == 1 {
            self.issue("MM003", "Unexpected scope end");
            return;
        }
        let closing = self.scopes.pop().unwrap();
        for row in closing.hypotheses.into_iter().rev() {
            let h = &self.facts.hypotheses[row];
            self.bindings.set(h.label, Binding::Closed);
            if h.kind == "$e" {
                self.essentials.pop();
            } else {
                let f = self.floats.get_mut(&h.formula[1]).unwrap();
                f.pop();
                if f.is_empty() {
                    self.floats.remove(&h.formula[1]);
                }
            }
        }
    }

    fn frame(&self, expr: &[Symbol]) -> Contract {
        ordered_frame(
            expr,
            &self.essentials,
            &self.floats,
            |i| &self.facts.hypotheses[i].formula,
            self.scopes
                .iter()
                .flat_map(|s| s.groups.iter().map(Vec::as_slice)),
            |id| self.facts.names.text(id),
        )
    }
}

/// Both the resident review and ordered units supply declaration-order rows.
/// Active groups must already be sorted by the same key used to order pairs.
pub(crate) fn ordered_frame<'a, K: Ord>(
    expr: &[Symbol],
    essentials: &[Row],
    floats: &HashMap<Symbol, Vec<Row>>,
    formula: impl Fn(Row) -> &'a [Symbol],
    groups: impl Iterator<Item = &'a [Symbol]>,
    key: impl Fn(Symbol) -> K,
) -> Contract {
    let mut hyps = essentials.to_vec();
    let mut vars: Vec<_> = expr
        .iter()
        .chain(essentials.iter().flat_map(|&i| formula(i)))
        .filter(|id| floats.contains_key(*id))
        .copied()
        .collect();
    vars.sort_unstable();
    vars.dedup();
    for var in &vars {
        hyps.extend(&floats[var]);
    }
    // IDs follow source order, including interleaved $f and $e hypotheses.
    hyps.sort_unstable();
    let mut pairs = Vec::new();
    for group in groups {
        let projected: Vec<_> = group
            .iter()
            .copied()
            .filter(|x| vars.binary_search(x).is_ok())
            .collect();
        for (i, &a) in projected.iter().enumerate() {
            for &b in &projected[i + 1..] {
                pairs.push((a, b));
            }
        }
    }
    pairs.sort_unstable_by_key(|&(x, y)| (key(x), key(y)));
    pairs.dedup();
    hyps.shrink_to_fit();
    pairs.shrink_to_fit();
    Contract {
        hypotheses: hyps,
        disjoint: pairs,
    }
}

pub(crate) fn label(w: &str) -> bool {
    !w.is_empty()
        && w.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
}

pub(crate) fn valid_code(code: &[&str]) -> bool {
    let mut prev = 0;
    for b in code.iter().flat_map(|s| s.bytes()) {
        if !b.is_ascii_uppercase() || (b == b'Z' && !(b'A'..=b'T').contains(&prev)) {
            return false;
        }
        prev = b;
    }
    prev != 0 && !(b'U'..=b'Y').contains(&prev)
}

// A saved result has a slot but recalling it does not repeat any named call.
pub(crate) fn decode(
    code: &[&str],
    size: usize,
    mut emit: impl FnMut(usize),
) -> Result<(), &'static str> {
    let mut bound = size;
    let mut prefix = 0;
    for b in code.iter().flat_map(|s| s.bytes()) {
        match b {
            b'A'..=b'T' => {
                let index = prefix * 20 + usize::from(b - b'A');
                if index >= bound {
                    return Err("unknown compressed proof reference");
                }
                if index < size {
                    emit(index);
                }
                prefix = 0;
            }
            b'U'..=b'Y' => {
                prefix = prefix * 5 + usize::from(b - b'U' + 1);
                if 20 * prefix >= bound {
                    return Err("unknown compressed proof reference");
                }
            }
            b'Z' => bound += 1,
            _ => return Err("invalid compressed proof encoding"),
        }
    }
    Ok(())
}

impl<'a> State<'a> {
    fn proof(&mut self, name: &str, proof: &[&'a str], mandatory: usize) -> Proof {
        let compressed = proof[0] == "(";
        let (written, code) = if compressed {
            let end = proof
                .iter()
                .position(|s| *s == ")")
                .expect("header checked");
            (&proof[1..end], &proof[end + 1..])
        } else {
            (proof, &[][..])
        };
        let valid = !compressed || valid_code(code);
        if !valid {
            self.issue("MM006", "Invalid compressed proof encoding");
        }
        #[cfg(feature = "sections")]
        let tick = std::time::Instant::now();
        let mut references = Vec::with_capacity(written.len());
        let mut slots = Vec::with_capacity(written.len());
        for &w in written {
            let id = self.facts.names.intern(w);
            references.push(id);
            let binding = match self.bindings.get(id) {
                Binding::Hypothesis => None,
                Binding::Assertion(row) => Some(row as usize),
                _ => {
                    self.issue(
                        "MM005",
                        format!("{name} uses unknown or inactive label {}", quoted_label(w)),
                    );
                    return Proof::default();
                }
            };
            slots.push(binding);
        }
        #[cfg(feature = "sections")]
        {
            self.times[3] += tick.elapsed();
        }
        #[cfg(feature = "sections")]
        let tick = std::time::Instant::now();
        let mut calls: Vec<(Row, usize)> = Vec::new();
        let mut call = |i: usize| {
            let Some(to) = slots[i] else { return };
            // A position from a different proof is valid only for the same row.
            let pos = &mut self.positions[to];
            if *pos < calls.len() && calls[*pos].0 == to {
                calls[*pos].1 += 1;
            } else {
                *pos = calls.len();
                calls.push((to, 1));
            }
        };
        if !compressed {
            for i in 0..slots.len() {
                call(i);
            }
        } else if valid {
            let result = decode(code, mandatory + slots.len(), |index| {
                if index >= mandatory {
                    call(index - mandatory);
                }
            });
            if let Err(reason) = result {
                self.facts
                    .unavailable_calls
                    .get_or_insert_with(|| format!("{name}: {reason}"));
            }
        }
        #[cfg(feature = "sections")]
        {
            self.times[4] += tick.elapsed();
        }
        Proof {
            compressed,
            references,
            calls: calls.into_boxed_slice(),
        }
    }

    fn statement(
        &mut self,
        name: &'a str,
        op: &'static str,
        body: &[&'a str],
        note: Note<'a>,
        owner: Option<Row>,
    ) {
        let scope = self.scopes.len() - 1;
        let mut split = body.len();
        if op == "$p" {
            let Some(at) = body.iter().position(|s| *s == "$=") else {
                self.issue("MM001", "Expected a formula and a nonempty proof");
                return;
            };
            split = at;
            let proof = &body[at + 1..];
            if at == 0 || proof.is_empty() || proof.contains(&"$=") {
                self.issue("MM001", "Expected a formula and a nonempty proof");
                return;
            }
            if proof.contains(&"?") {
                self.issue("MM004", format!("Unfinished proof {name}"));
                return;
            }
            if proof[0] == "(" && !proof.contains(&")") {
                self.issue("MM006", "Unclosed compressed proof header");
                return;
            }
        }
        #[cfg(feature = "sections")]
        let tick = std::time::Instant::now();
        let expr: Vec<_> = body[..split]
            .iter()
            .map(|w| self.facts.names.intern(w))
            .collect();
        #[cfg(feature = "sections")]
        {
            self.times[1] += tick.elapsed();
        }
        if op == "$c" && scope > 0 {
            self.issue("MM003", "Constant declaration in a local scope");
        }
        if op == "$f" && expr.len() != 2 {
            self.issue("MM001", "Expected a typecode and a variable");
        }
        if op == "$d" {
            let mut group = expr.clone();
            group.sort_unstable_by_key(|v| self.facts.names.text(*v));
            if group.len() < 2 || group.windows(2).any(|v| v[0] == v[1]) {
                self.issue(
                    "MM001",
                    "Distinct variable lists require at least two different variables",
                );
            }
            self.scopes[scope].groups.push(group);
        }
        let id = self.facts.names.intern(name);
        let index = self.facts.declarations.len();
        #[cfg(feature = "sections")]
        let tick = std::time::Instant::now();
        let frame = matches!(op, "$p" | "$a").then(|| self.frame(&expr));
        #[cfg(feature = "sections")]
        {
            self.times[2] += tick.elapsed();
        }
        let proof = (op == "$p").then(|| {
            self.proof(
                name,
                &body[split + 1..],
                frame.as_ref().unwrap().hypotheses.len(),
            )
        });
        if body
            .iter()
            .any(|w| w.starts_with('$') && !(op == "$p" && *w == "$="))
        {
            self.issue("MM001", "Unexpected directive in statement");
        }
        if op == "$c" {
            if let Some(box_id) = owner {
                for token in expr {
                    self.facts.constants.insert(token, (box_id, self.line));
                }
            }
        } else if !name.is_empty() {
            let binding = if frame.is_some() {
                Binding::Assertion(index as u32)
            } else {
                Binding::Hypothesis
            };
            if self.bindings.set(id, binding) != Binding::Fresh {
                self.issue("MM002", format!("Duplicate label '{name}'"));
            }

            if op == "$e" || (op == "$f" && expr.len() == 2) {
                let h = self.facts.hypotheses.len();
                self.scopes[scope].hypotheses.push(h);
                if op == "$e" {
                    self.essentials.push(h);
                } else {
                    self.floats.entry(expr[1]).or_default().push(h);
                }
                self.facts.hypotheses.push(Hypothesis {
                    kind: op,
                    label: id,
                    formula: expr.clone(),
                });
            }
            if op != "$f" {
                self.positions.push(usize::MAX);
                self.facts.record_label(id);
                self.facts.declarations.push(Declaration {
                    label: id,
                    kind: op,
                    line: self.line,
                    owner,
                    formula: expr,
                    note,
                    contract: frame,
                    proof,
                    earlier: None,
                });
            }
        }
    }
}

fn quoted_label(w: &str) -> String {
    let delimiter = if w.contains('\'') && !w.contains('"') {
        '"'
    } else {
        '\''
    };
    let s = w
        .replace('\\', "\\\\")
        .replace(delimiter, &format!("\\{delimiter}"));
    format!("{delimiter}{s}{delimiter}")
}

// A no-op hook in the full pass. Only accepted root statements are restart points.
fn walk<'a>(
    file: &str,
    text: &'a str,
    lexer: &mut Lexer<'a>,
    state: &mut State<'a>,
    mut root: impl FnMut(&mut Lexer<'a>, &mut State<'a>, usize, bool),
) -> Result<(), String> {
    let end = |word: &str| word.as_ptr() as usize + word.len() - text.as_ptr() as usize;
    root(lexer, state, 0, false);
    let mut body = Vec::new();
    loop {
        #[cfg(feature = "sections")]
        let tick = std::time::Instant::now();
        let mut note = Note::default();
        let Some(first) = lexer.next(Some(&mut note))? else {
            break;
        };
        let line = lexer.line;
        if first == "$[" {
            return Err("includes require the R17 resolver".into());
        }
        if first == "${" || first == "$}" {
            state.line = line;
            if first == "${" {
                state.scopes.push(Scope {
                    line,
                    ..Scope::default()
                });
            } else {
                state.close();
                if state.scopes.len() == 1 {
                    root(lexer, state, end(first), false);
                }
            }
            continue;
        }
        let (name, op) = match first {
            "$c" => ("", "$c"),
            "$v" => ("", "$v"),
            "$d" => ("", "$d"),
            _ => {
                let op = match lexer.next(None)? {
                    Some("$a") => "$a",
                    Some("$p") => "$p",
                    Some("$f") => "$f",
                    Some("$e") => "$e",
                    _ => "",
                };
                if !label(first) || op.is_empty() {
                    return Err(format!(
                        "{file}:{line}: invalid statement near {}",
                        quoted_label(first)
                    ));
                }
                (first, op)
            }
        };
        body.clear();
        let last = loop {
            match lexer.next(None)? {
                Some(word @ "$.") => break word,
                None => return Err("EOF before $.".into()),
                Some(word) => body.push(word),
            }
        };
        if body.is_empty() {
            return Err(format!("{file}:{line}: empty {op}"));
        }
        state.line = line;
        #[cfg(feature = "sections")]
        {
            state.times[0] += tick.elapsed();
        }
        state.statement(name, op, &body, note, lexer.owner);
        if state.scopes.len() == 1 {
            root(
                lexer,
                state,
                end(last),
                matches!(op, "$e" | "$f" | "$d" | "$c"),
            );
        }
    }
    if state.scopes.len() > 1 {
        state.line = state.scopes.last().unwrap().line;
        state.issue("MM003", "Unclosed scope");
    }
    Ok(())
}

// Hash and compare a borrowed projection. Keep the statement and its
// hypotheses in the snapshot, with no per-proof vector of borrowed pairs.
struct Literal<'a>(&'a Snapshot<'a>, Row);

impl Literal<'_> {
    fn frame(&self) -> &Contract {
        self.0.declarations[self.1].contract.as_ref().unwrap()
    }

    fn hypotheses(&self) -> impl Iterator<Item = (&'static str, &[Symbol])> {
        self.frame().hypotheses.iter().map(|&id| {
            let h = &self.0.hypotheses[id];
            (h.kind, h.formula.as_slice())
        })
    }
}

impl std::hash::Hash for Literal<'_> {
    fn hash<H: std::hash::Hasher>(&self, state: &mut H) {
        self.0.declarations[self.1].formula.hash(state);
        self.frame().hypotheses.len().hash(state);
        for pair in self.hypotheses() {
            pair.hash(state);
        }
        self.frame().disjoint.hash(state);
    }
}

impl PartialEq for Literal<'_> {
    fn eq(&self, other: &Self) -> bool {
        self.0.declarations[self.1].formula == other.0.declarations[other.1].formula
            && self.frame().disjoint == other.frame().disjoint
            && self.hypotheses().eq(other.hypotheses())
    }
}
impl Eq for Literal<'_> {}

fn matches(facts: &mut Snapshot<'_>) {
    let mut first =
        HashMap::with_capacity(facts.declarations.iter().filter(|d| d.kind == "$p").count());
    let mut earlier = Vec::new();
    for (i, d) in facts.declarations.iter().enumerate() {
        if d.kind != "$p" {
            continue;
        }
        let key = Literal(facts, i);
        let prior = *first.entry(key).or_insert(i);
        if prior != i {
            earlier.push((i, prior));
        }
    }
    drop(first);
    for (i, prior) in earlier {
        facts.declarations[i].earlier = Some(prior);
    }
}

pub fn collect<'a>(file: &str, text: &'a str) -> Result<Snapshot<'a>, String> {
    let mut state = State {
        line: 1,
        scopes: vec![Scope::default()],
        ..State::default()
    };
    let mut lex = Lexer::new(text);
    if let Err(reason) = walk(file, text, &mut lex, &mut state, |_, _, _, _| {}) {
        if reason == "includes require the R17 resolver" {
            return Err(reason);
        }
        state.issue("MM001", reason);
    }
    if text.is_empty() {
        state.issue("MM001", "Empty Metamath source");
    }
    let mut facts = state.facts;
    facts.owners = lex.owners;
    #[cfg(feature = "sections")]
    let tick = std::time::Instant::now();
    if facts.issues.is_empty() {
        matches(&mut facts);
    }
    #[cfg(feature = "sections")]
    {
        state.times[5] += tick.elapsed();
        eprintln!("{:?}", state.times.map(|t| t.as_secs_f64()));
    }
    Ok(facts)
}
