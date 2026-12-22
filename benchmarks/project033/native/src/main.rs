//! Standalone baseline. No project discovery, persistent cache or proof verdict.
use std::io::{self, Write};
use std::path::Path;

fn main() -> Result<std::process::ExitCode, String> {
    let mut args = std::env::args().skip(1);
    let file = args.next().ok_or("expected one file")?;
    let mut targets = vec![];
    let mut audit = false;
    let mut timing = false;
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--review-target" => targets.push(args.next().ok_or("missing target")?),
            "--facts" => audit = true,
            "--timing" => timing = true,
            _ => return Err(format!("unknown flag {flag}")),
        }
    }
    let result = skfd_analysis_baseline::run(Path::new(&file), &targets, audit)?;
    io::stdout()
        .lock()
        .write_all(result.bytes.as_bytes())
        .map_err(|e| e.to_string())?;
    if timing {
        eprintln!("{:?}", result.stages.map(|t| t.as_secs_f64()));
    }
    Ok(std::process::ExitCode::from(result.status as u8))
}
