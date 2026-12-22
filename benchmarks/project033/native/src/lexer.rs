//! Single physical file. Lines refer to the normalized UTF-8 input.
use std::str::{Split, SplitWhitespace};

#[derive(Clone, Copy, Default)]
pub struct Note<'a> {
    pub line: usize,
    pub text: &'a str,
}

impl<'a> Note<'a> {
    pub fn words(&self) -> impl Iterator<Item = (usize, &'a str)> {
        let start = self.line;
        self.text
            .split('\n')
            .enumerate()
            .flat_map(move |(i, s)| s.split_whitespace().map(move |w| (start + i, w)))
    }
}

pub struct Lexer<'a> {
    input: &'a str,
    lines: Split<'a, char>,
    words: SplitWhitespace<'a>,
    pub line: usize,
    pub owners: Vec<String>,
    pub owner: Option<usize>,
}

impl<'a> Lexer<'a> {
    pub fn new(input: &'a str) -> Self {
        Self {
            input,
            lines: input.split('\n'),
            words: "".split_whitespace(),
            line: 0,
            owners: vec![],
            owner: None,
        }
    }

    // The supplied suffix starts just after a complete root statement.
    pub(crate) fn resume(&mut self, rest: &'a str, line: usize) {
        self.input = rest;
        self.lines = rest.split('\n');
        self.words = "".split_whitespace();
        self.line = line - 1;
    }

    fn raw(&mut self) -> Option<&'a str> {
        loop {
            if let Some(word) = self.words.next() {
                return Some(word);
            }
            self.words = self.lines.next()?.split_whitespace();
            self.line += 1;
        }
    }

    pub(crate) fn section(&mut self, note: Note<'_>) {
        let mut words = note.text.split_whitespace();
        let Some(first) = words.next() else { return };
        if first.starts_with("#*#*")
            && words.next() == Some("Mathbox")
            && words.next() == Some("for")
            && words.next_back() == Some(first)
        {
            let owner = words.collect::<Vec<_>>().join(" ");
            if !owner.is_empty() {
                self.owner = Some(self.owners.len());
                self.owners.push(owner);
            }
        } else if first == "(End" {
            if let Some(id) = self.owner {
                if words.collect::<Vec<_>>().join(" ")
                    == format!("of {}'s mathbox.)", self.owners[id])
                {
                    self.owner = None;
                }
            }
        }
    }

    // Only leading comments set sections. Keep just the last leading description.
    pub fn next(&mut self, mut leading: Option<&mut Note<'a>>) -> Result<Option<&'a str>, String> {
        loop {
            let w = self.raw();
            if w != Some("$(") {
                return Ok(w);
            }
            let line = self.line;
            let start = w.unwrap().as_ptr() as usize + 2 - self.input.as_ptr() as usize;
            loop {
                let word = self.raw().ok_or("unclosed comment at end of file")?;
                if word == "$)" {
                    if let Some(out) = &mut leading {
                        let end = word.as_ptr() as usize - self.input.as_ptr() as usize;
                        **out = Note {
                            line,
                            text: &self.input[start..end],
                        };
                        self.section(**out);
                    }
                    break;
                }
                if word.contains("$(") || word.contains("$)") {
                    return Err(format!("unexpected comment delimiter in '{word}'"));
                }
            }
        }
    }
}
