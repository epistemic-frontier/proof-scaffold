//! R22 one-file downstream control. Reuse the existing frame builder, proof
//! decoder, ownership tracker, literal comparison, fact export and review rules.
use super::{matches, Lexer, Note, Scope, State};
use crate::frontend::{single, Event, Span};
use crate::Snapshot;

pub(crate) fn collect(text: &str) -> Result<Snapshot<'_>, String> {
    let mut state = State {
        scopes: vec![Scope::default()],
        ..State::default()
    };
    let mut sections = Lexer::new("");
    let mut formula = Vec::new();
    let slice = |site: Span| &text[site.start as usize..site.end as usize];
    let note = |site: Span| Note {
        line: site.line as usize,
        text: &text[site.start as usize + 2..site.end as usize - 2],
    };
    single(text, |_, event| match event {
        Event::Comment {
            site,
            leading: true,
            ..
        } => sections.section(note(site)),
        Event::Statement {
            site,
            label,
            op,
            body,
            description,
        } => {
            state.line = site.line as usize;
            let kind = match op.text {
                "${" => {
                    state.scopes.push(Scope {
                        line: state.line,
                        ..Scope::default()
                    });
                    return;
                }
                "$}" => {
                    state.close();
                    return;
                }
                "$c" => "$c",
                "$v" => "$v",
                "$d" => "$d",
                "$a" => "$a",
                "$p" => "$p",
                "$e" => "$e",
                "$f" => "$f",
                _ => unreachable!("statement opcode was validated"),
            };
            formula.clear();
            formula.extend(body.iter().map(|w| slice(w.site)));
            state.statement(
                label.map_or("", |t| slice(t.site)),
                kind,
                &formula,
                description.map_or_else(Note::default, |(s, _)| note(s)),
                sections.owner,
            );
        }
        _ => {}
    })?;
    let mut facts = state.facts;
    if text.is_empty()
        || state.scopes.len() != 1
        || !facts.issues.is_empty()
        || facts.unavailable_calls.is_some()
    {
        return Err("projection requires complete, statically accepted facts".into());
    }
    facts.owners = sections.owners;
    matches(&mut facts);
    Ok(facts)
}

#[test]
fn projection_preserves_rule_inputs_and_refuses_partial_facts() {
    let text = "$( #*#* Mathbox for Ada #*#* $) $c T $. $v x y $. fx $f T x $. \
                ${ h $e T x $. fy $f T y $. $d x y $. a $a T y $. \
                $( See ~ a . $) goal $p T y $= ( a ) ABCD $. $}";
    let a = super::collect("local", text).unwrap();
    let b = collect(text).unwrap();
    assert_eq!(crate::output::audit(&a), crate::output::audit(&b));
    for invalid in [
        "$[ file $]",
        "a $a T $. a $a T $.",
        "t $p T $= ( ) A $.",
        "${",
    ] {
        assert!(collect(invalid).is_err());
    }
}
