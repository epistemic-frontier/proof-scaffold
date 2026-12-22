#![cfg(feature = "frontend")]

use skfd_analysis_baseline::frontend::{walk, Event, Input, Span};

#[test]
fn locations_recover_original_bytes_and_only_the_last_leading_note() {
    let text = "$( first $)\r\n$( 注\r\n about $)\rth $( in $) $p T \u{1c}x\u{a0}$= ( a ) AB $. $( tail $)";
    let mut comments = Vec::new();
    let mut labels = Vec::new();
    let mut end = 0;
    let slice = |s: Span| &text[s.start as usize..s.end as usize];
    let result = walk(
        text.as_bytes().to_vec(),
        |_, _, _| panic!(),
        |file, ev| {
            assert_eq!(file, 0);
            match ev {
                Event::Word(w) => {
                    assert!(end <= w.site.start);
                    assert_eq!(slice(w.site), w.text);
                    end = w.site.end;
                }
                Event::Comment { site, leading, .. } => comments.push((slice(site), leading)),
                Event::Statement {
                    site,
                    label,
                    op,
                    body,
                    description,
                } => {
                    assert_eq!(site.line, 4);
                    assert_eq!(slice(site), "th $( in $) $p T \u{1c}x\u{a0}$= ( a ) AB $.");
                    assert_eq!(slice(label.unwrap().site), "th");
                    assert_eq!(op.text, "$p");
                    assert_eq!(
                        body.iter().map(|w| w.text).collect::<Vec<_>>(),
                        ["T", "x", "$=", "(", "a", ")", "AB"]
                    );
                    let (note, words) = description.unwrap();
                    assert_eq!(slice(note), "$( 注\r\n about $)");
                    assert_eq!((words[0].site.line, words[1].site.line), (2, 3));
                    labels.push(site.line);
                }
                _ => panic!(),
            }
        },
    )
    .unwrap();
    assert_eq!(result.statements, 1);
    assert_eq!(labels, [4]);
    assert_eq!(
        comments,
        [
            ("$( first $)", true),
            ("$( 注\r\n about $)", true),
            ("$( in $)", false),
            ("$( tail $)", true)
        ]
    );
}

#[test]
fn include_resumes_the_parent_line_without_exporting_a_pending_description() {
    let root = "$( $[ hidden $] $) $[ child $] $[ $( file $) child $] z $a T $. $}";
    let mut events = Vec::new();
    let mut first = true;
    let totals = walk(
        root.as_bytes().to_vec(),
        |file, _, name| {
            assert_eq!((file, name), (0, "child"));
            if std::mem::take(&mut first) {
                Input::New(b"${ \r\nx $a T $. $( stray $)".to_vec())
            } else {
                Input::Known(1)
            }
        },
        |file, e| match e {
            Event::Include { site, reused, .. } => events.push((
                file,
                site.line,
                if reused { "reuse" } else { "enter" }.to_owned(),
            )),
            Event::Statement {
                site,
                op,
                description,
                ..
            } => {
                assert!(description.is_none());
                events.push((file, site.line, op.text.to_owned()));
            }
            _ => {}
        },
    )
    .unwrap();
    assert_eq!(
        events,
        [
            (0, 1, "enter".into()),
            (1, 1, "${".into()),
            (1, 2, "$a".into()),
            (0, 1, "reuse".into()),
            (0, 1, "$a".into()),
            (0, 1, "$}".into())
        ]
    );
    assert_eq!(
        (
            totals.files,
            totals.statements,
            totals.includes,
            totals.repeats
        ),
        (2, 4, 2, 1)
    );
}

#[test]
fn child_error_precedes_a_bad_parent_suffix() {
    let failure = walk(
        b"\n $[ child $] bad".to_vec(),
        |_, _, _| Input::New(b"\n$( bad".to_vec()),
        |_, _| {},
    )
    .unwrap_err();
    assert_eq!(
        failure.chain,
        [(
            0,
            Span {
                start: 2,
                end: 13,
                line: 2
            }
        )]
    );
    assert_eq!(
        (failure.issue.file, failure.issue.code),
        (1, "unclosed_comment")
    );
    assert_eq!(
        failure.issue.site,
        Span {
            start: 1,
            end: 3,
            line: 2
        }
    );
}

#[test]
fn depth_is_iterative_and_active_ancestors_are_not_duplicates() {
    let failure = walk(
        b"$[ a $]".to_vec(),
        |id, _, _| {
            if id < 4096 {
                Input::New(b"$[ a $]".to_vec())
            } else {
                Input::Known(0)
            }
        },
        |_, _| {},
    )
    .unwrap_err();
    assert_eq!(failure.issue.code, "cycle");
    assert_eq!(failure.issue.file, 4096);
    assert_eq!(failure.chain.len(), 4096);
}

#[test]
fn explicit_errors_cover_input_and_plan_failures() {
    for (source, code) in [
        ("$[ child $]", "unknown_file"),
        ("$[ $]", "invalid_include"),
        ("x $d", "statement"),
        ("x $a $.", "empty"),
        ("x $p T", "unterminated"),
        ("$( test$( $)", "comment_delimiter"),
    ] {
        let issue = walk(
            source.as_bytes().to_vec(),
            |_, _, _| Input::Known(3),
            |_, _| {},
        )
        .unwrap_err()
        .issue;
        assert_eq!(issue.code, code);
    }
    let err = walk(b"a $a T $.\r\n\xff".to_vec(), |_, _, _| panic!(), |_, _| {}).unwrap_err();
    assert_eq!(
        (err.issue.code, err.issue.site.line, err.issue.site.start),
        ("utf8", 2, 11)
    );
}
