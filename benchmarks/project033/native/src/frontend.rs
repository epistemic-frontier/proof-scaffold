//! R22. A physical file is an immutable byte string identified by its plan index.
//! The kernel neither opens paths nor interprets package policy. Its sink is
//! provisional: callers may publish results only when the entire walk succeeds.
#[cfg(feature = "python")]
pub(crate) mod bridge;

use crate::parse::label;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Span {
    pub start: u32,
    pub end: u32,
    pub line: u32,
}

impl Span {
    fn through(self, end: Self) -> Self {
        Self {
            end: end.end,
            ..self
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Token<'a> {
    pub site: Span,
    pub text: &'a str,
}

#[derive(Debug)]
pub enum Event<'a> {
    /// Includes delimiters, comments and the unexpanded include syntax.
    Word(Token<'a>),
    Comment {
        site: Span,
        leading: bool,
        words: &'a [Token<'a>],
    },
    Include {
        site: Span,
        name: Token<'a>,
        child: usize,
        reused: bool,
    },
    Statement {
        site: Span,
        label: Option<Token<'a>>,
        op: Token<'a>,
        body: &'a [Token<'a>],
        /// Only $a and $p have descriptions. An empty comment is observable.
        description: Option<(Span, &'a [Token<'a>])>,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Issue {
    pub file: usize,
    pub site: Span,
    pub code: &'static str,
}

#[derive(Debug)]
pub struct Failure {
    pub issue: Issue,
    /// Physical include directives, outermost first. For a cycle, the final
    /// attempted edge is the issue itself and is not on the active stack.
    pub chain: Vec<(usize, Span)>,
}

pub enum Input {
    /// A first visit gets the next dense file ID in discovery order.
    New(Vec<u8>),
    Known(usize),
    Denied(&'static str),
}

#[derive(Default, Debug)]
pub struct Counts {
    pub files: usize,
    pub statements: usize,
    pub includes: usize,
    pub repeats: usize,
    pub peak_depth: usize,
}

struct File {
    id: usize,
    text: String,
    decode_fault: Option<Issue>,
    offset: usize,
    line: u32,
}

fn whitespace(c: char) -> bool {
    // str.split() includes four additional C0 separators.
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

fn line_at(bytes: &[u8]) -> u32 {
    1 + bytes
        .iter()
        .enumerate()
        .filter(|&(i, b)| *b == b'\r' || (*b == b'\n' && (i == 0 || bytes[i - 1] != b'\r')))
        .count() as u32
}

impl File {
    fn new(
        id: usize,
        raw: Vec<u8>,
        visible: &mut impl FnMut(&[u8]) -> usize,
    ) -> Result<Self, Issue> {
        // Leave room for a one-based EOF line, even for all-newline inputs.
        if raw.len() >= u32::MAX as usize {
            return Err(Issue {
                file: id,
                site: Span {
                    start: 0,
                    end: 0,
                    line: 1,
                },
                code: "size",
            });
        }
        let (text, decode_fault) = match String::from_utf8(raw) {
            Ok(text) => (text, None),
            Err(bad) => {
                let i = bad.utf8_error().valid_up_to();
                let end = bad
                    .utf8_error()
                    .error_len()
                    .map_or(bad.as_bytes().len(), |n| i + n);
                let issue = Issue {
                    file: id,
                    code: "utf8",
                    site: Span {
                        start: i as u32,
                        end: end as u32,
                        line: line_at(&bad.as_bytes()[..i]),
                    },
                };
                // A buffered host can already have returned complete earlier lines.
                // Only its decoder knows where the failing read began.
                let prefix = visible(bad.as_bytes());
                if prefix == 0 || prefix > i {
                    return Err(issue);
                }
                let mut bytes = bad.into_bytes();
                bytes.truncate(prefix);
                let text = String::from_utf8(bytes).map_err(|_| issue.clone())?;
                (text, Some(issue))
            }
        };
        Ok(Self {
            id,
            text,
            decode_fault,
            offset: 0,
            line: 1,
        })
    }
}

// Keep a reusable buffer per active file. Tokens point into the raw source.
// No token row or span vector needs to survive an entire database.
struct Reader<'a, 's, F> {
    file: usize,
    text: &'a str,
    decode_fault: Option<&'a Issue>,
    pos: usize,
    line: u32,
    sink: &'s mut F,
}

impl<'a, F: FnMut(usize, Event<'_>)> Reader<'a, '_, F> {
    fn issue(&self, site: Span, code: &'static str) -> Issue {
        Issue {
            file: self.file,
            site,
            code,
        }
    }

    fn raw(&mut self) -> Result<Option<Token<'a>>, Issue> {
        let bytes = self.text.as_bytes();
        let mut i = self.pos;
        while i < bytes.len() {
            match bytes[i] {
                b'\r' => {
                    self.line += 1;
                    i += 1 + usize::from(bytes.get(i + 1) == Some(&b'\n'));
                }
                b'\n' => {
                    self.line += 1;
                    i += 1;
                }
                b' ' | b'\t' | 11 | 12 | 28..=31 => i += 1,
                128.. => {
                    let c = self.text[i..].chars().next().unwrap();
                    if !whitespace(c) {
                        break;
                    }
                    i += c.len_utf8();
                }
                _ => break,
            }
        }
        if i == bytes.len() {
            self.pos = i;
            return self
                .decode_fault
                .map_or(Ok(None), |issue| Err(issue.clone()));
        }
        let start = i;
        while i < bytes.len() {
            match bytes[i] {
                b' ' | 9..=13 | 28..=31 => break,
                128.. => {
                    let c = self.text[i..].chars().next().unwrap();
                    if whitespace(c) {
                        break;
                    }
                    i += c.len_utf8();
                }
                _ => i += 1,
            }
        }
        self.pos = i;
        let token = Token {
            site: Span {
                start: start as u32,
                end: i as u32,
                line: self.line,
            },
            text: &self.text[start..i],
        };
        (self.sink)(self.file, Event::Word(token));
        Ok(Some(token))
    }

    fn next(
        &mut self,
        leading: bool,
        words: &mut Vec<Token<'a>>,
    ) -> Result<(Option<Token<'a>>, Option<Span>), Issue> {
        let mut last = None;
        loop {
            let Some(open) = self.raw()? else {
                return Ok((None, last));
            };
            if open.text != "$(" {
                return Ok((Some(open), last));
            }
            words.clear();
            loop {
                let w = self
                    .raw()?
                    .ok_or_else(|| self.issue(open.site, "unclosed_comment"))?;
                if w.text == "$)" {
                    let site = open.site.through(w.site);
                    (self.sink)(
                        self.file,
                        Event::Comment {
                            site,
                            leading,
                            words,
                        },
                    );
                    last = Some(site);
                    break;
                }
                if w.text.contains("$(") || w.text.contains("$)") {
                    return Err(self.issue(w.site, "comment_delimiter"));
                }
                words.push(w);
            }
        }
    }

    fn inner(&mut self, scratch: &mut Vec<Token<'a>>) -> Result<Option<Token<'a>>, Issue> {
        self.next(false, scratch).map(|(word, _)| word)
    }

    /// Run until an active include or physical EOF. A child must be read before
    /// even lexing the following parent token, including on malformed input.
    fn until_include(&mut self, counts: &mut Counts) -> Result<Option<(Span, Token<'a>)>, Issue> {
        let (mut note, mut scratch, mut body) = (Vec::new(), Vec::new(), Vec::new());
        loop {
            let (word, description) = self.next(true, &mut note)?;
            let Some(first) = word else {
                return Ok(None);
            };
            if first.text == "$[" {
                let bad = self.issue(first.site, "invalid_include");
                let Some(name) = self.inner(&mut scratch)? else {
                    return Err(bad);
                };
                if name.text.contains('$') {
                    return Err(bad);
                }
                let Some(end) = self.inner(&mut scratch)? else {
                    return Err(bad);
                };
                if end.text != "$]" {
                    return Err(bad);
                }
                return Ok(Some((first.site.through(end.site), name)));
            }
            let (name, op) = match first.text {
                "${" | "$}" | "$c" | "$v" | "$d" => (None, first),
                _ => {
                    let op = self.inner(&mut scratch)?;
                    match op {
                        Some(t)
                            if label(first.text) && matches!(t.text, "$f" | "$e" | "$a" | "$p") =>
                        {
                            (Some(first), t)
                        }
                        _ => return Err(self.issue(first.site, "statement")),
                    }
                }
            };
            body.clear();
            let mut site = first.site;
            if !matches!(op.text, "${" | "$}") {
                loop {
                    let w = self
                        .inner(&mut scratch)?
                        .ok_or_else(|| self.issue(first.site, "unterminated"))?;
                    if w.text == "$." {
                        if body.is_empty() {
                            return Err(self.issue(first.site, "empty"));
                        }
                        site.end = w.site.end;
                        break;
                    }
                    body.push(w);
                }
            }
            let description = description
                .filter(|_| matches!(op.text, "$a" | "$p"))
                .map(|s| (s, note.as_slice()));
            (self.sink)(
                self.file,
                Event::Statement {
                    site,
                    label: name,
                    op,
                    body: &body,
                    description,
                },
            );
            counts.statements += 1;
        }
    }
}

/// Caller owns file identity, authorization and immutable contents. File 0 is
/// the entry. A repeated target must return Known, including for a cycle.
/// The standalone profile validates the whole physical file on entry.
pub fn walk(
    entry: Vec<u8>,
    resolve: impl FnMut(usize, Span, &str) -> Input,
    sink: impl FnMut(usize, Event<'_>),
) -> Result<Counts, Failure> {
    walk_with_decoder(entry, |_| 0, resolve, sink)
}

fn walk_with_decoder(
    entry: Vec<u8>,
    mut visible: impl FnMut(&[u8]) -> usize,
    mut resolve: impl FnMut(usize, Span, &str) -> Input,
    mut sink: impl FnMut(usize, Event<'_>),
) -> Result<Counts, Failure> {
    let mut chain = Vec::new();
    let mut active = vec![true];
    let mut counts = Counts {
        files: 1,
        peak_depth: 1,
        ..Counts::default()
    };
    let mut stack = vec![File::new(0, entry, &mut visible).map_err(|issue| Failure {
        issue,
        chain: vec![],
    })?];
    while let Some(parent) = stack.last_mut() {
        let mut reader = Reader {
            file: parent.id,
            text: &parent.text,
            decode_fault: parent.decode_fault.as_ref(),
            pos: parent.offset,
            line: parent.line,
            sink: &mut sink,
        };
        let Some((site, name)) = reader.until_include(&mut counts).map_err(|issue| Failure {
            issue,
            chain: chain.clone(),
        })?
        else {
            active[parent.id] = false;
            stack.pop();
            chain.pop();
            continue;
        };
        parent.offset = reader.pos;
        parent.line = reader.line;
        let fail = |code| Failure {
            issue: Issue {
                file: parent.id,
                site,
                code,
            },
            chain: chain.clone(),
        };
        counts.includes += 1;
        let input = resolve(parent.id, site, name.text);
        let child = match input {
            Input::Denied(code) => return Err(fail(code)),
            Input::Known(id) => match active.get(id) {
                Some(true) => return Err(fail("cycle")),
                Some(false) => id,
                None => return Err(fail("unknown_file")),
            },
            Input::New(_) => active.len(),
        };
        let reused = child < active.len();
        sink(
            parent.id,
            Event::Include {
                site,
                name,
                child,
                reused,
            },
        );
        if let Input::New(bytes) = input {
            chain.push((parent.id, site));
            let file = File::new(child, bytes, &mut visible).map_err(|issue| Failure {
                issue,
                chain: chain.clone(),
            })?;
            stack.push(file);
            active.push(true);
            counts.files += 1;
            counts.peak_depth = counts.peak_depth.max(stack.len());
        } else {
            counts.repeats += 1;
        }
    }
    Ok(counts)
}

/// Borrow a single pinned input when a downstream projection retains slices.
/// Includes need the file-plan interface and must never be silently flattened.
#[cfg(any(test, feature = "python"))]
pub(crate) fn single(text: &str, mut sink: impl FnMut(usize, Event<'_>)) -> Result<(), String> {
    if text.len() >= u32::MAX as usize {
        return Err("file too large".into());
    }
    let mut reader = Reader {
        file: 0,
        text,
        decode_fault: None,
        pos: 0,
        line: 1,
        sink: &mut sink,
    };
    match reader.until_include(&mut Counts::default()) {
        Ok(None) => Ok(()),
        Ok(Some(_)) => Err("projection requires a single file".into()),
        Err(issue) => Err(format!("{} at line {}", issue.code, issue.site.line)),
    }
}
