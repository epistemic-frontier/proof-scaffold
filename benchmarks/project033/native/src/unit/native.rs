use super::*;
use crate::frontend::{Event, Span, Token};

/// Resolve a self-contained native unit directly from R22 events. Package
/// scopes with external inputs enter through the resolved LIR adapter instead.
#[derive(Default)]
pub struct Native {
    fold: Fold,
    math: HashMap<String, u32>,
    labels: HashMap<String, u32>,
    exports: Vec<u32>,
    expr: Vec<u32>,
    refs: Vec<u32>,
    code: String,
    error: Option<String>,
}

impl Native {
    pub fn new(name: String, kind: u32) -> Result<Self, String> {
        let mut input = Self::default();
        input.fold.begin(name.clone(), name, kind, NONE)?;
        Ok(input)
    }

    fn declare(&mut self, token: &str, kind: u32, public: bool) -> Result<u32, String> {
        if token.contains('$') {
            return Err(format!("invalid symbol {token}"));
        }
        let dict = if kind == LABEL {
            &mut self.labels
        } else {
            &mut self.math
        };
        let im = &mut self.fold.image;
        let id = if let Some(&id) = dict.get(token) {
            if im.symbol(id)?.kind != kind {
                return Err(format!("conflicting symbol {token}"));
            }
            id
        } else {
            let id = pos(im.symbols.len())?;
            dict.insert(token.to_owned(), id);
            im.symbols.push(Symbol::new(
                im.units[0].origin.clone(),
                token.to_owned(),
                kind,
                NONE,
            ));
            id
        };
        if public {
            self.exports.push(id);
        }
        Ok(id)
    }

    #[cfg(feature = "operations")]
    pub(super) fn active(&self) -> Option<&Fold> {
        self.error.is_none().then_some(&self.fold)
    }

    pub fn event(&mut self, file: usize, event: Event<'_>) {
        if let Event::Statement {
            site,
            label,
            op,
            body,
            ..
        } = event
        {
            if self.error.is_none() {
                self.error = self.statement(file, site, label, op, body).err().map(|e| {
                    format!(
                        "file {file} line {} [{}..{}]: {e}",
                        site.line, site.start, site.end
                    )
                });
            }
        }
    }

    fn statement(
        &mut self,
        file: usize,
        site: Span,
        label: Option<Token<'_>>,
        token: Token<'_>,
        mut body: &[Token<'_>],
    ) -> Result<(), String> {
        let op = match token.text {
            "${" => OPEN,
            "$}" => CLOSE,
            "$c" => C,
            "$v" => V,
            "$d" => D,
            "$f" => F,
            "$e" => E,
            "$a" => A,
            "$p" => P,
            _ => return Err("unknown directive".into()),
        };
        self.expr.clear();
        self.refs.clear();
        self.code.clear();
        if op == P {
            let equal = body
                .iter()
                .position(|t| t.text == "$=")
                .ok_or("missing $=")?;
            let proof = &body[equal + 1..];
            body = &body[..equal];
            let refs = if proof.first().is_some_and(|w| w.text == "(") {
                let end = proof
                    .iter()
                    .position(|w| w.text == ")")
                    .ok_or("unterminated table")?;
                for chunk in &proof[end + 1..] {
                    self.code.push_str(chunk.text);
                }
                if self.code.is_empty() {
                    return Err("empty compressed code".into());
                }
                &proof[1..end]
            } else {
                proof
            };
            for t in refs {
                self.refs.push(
                    *self
                        .labels
                        .get(t.text)
                        .ok_or_else(|| format!("unknown proof reference {}", t.text))?,
                );
            }
        }
        let outer = self.fold.scopes.len() == 1;
        for word in body {
            let id = match op {
                C | V => self.declare(word.text, if op == C { CONST } else { VAR }, outer)?,
                _ => *self
                    .math
                    .get(word.text)
                    .ok_or_else(|| format!("unknown math token {}", word.text))?,
            };
            self.expr.push(id);
        }
        let public = matches!(op, A | P)
            || (op == F && outer && self.fold.image.units[0].kind == FOUNDATION);
        let label = if let Some(t) = label {
            self.declare(t.text, LABEL, public)?
        } else {
            NONE
        };
        self.fold.emit(Statement {
            op,
            label,
            ordinal: pos(self.fold.image.rows.len())?,
            site: [pos(file)?, site.start, site.end, site.line],
            expr: &self.expr,
            refs: &self.refs,
            text: &self.code,
        })
    }

    pub fn finish(mut self) -> Result<Image, String> {
        if let Some(err) = self.error {
            return Err(err);
        }
        self.fold.end(&self.exports)?;
        self.fold.image.finish()
    }
}
