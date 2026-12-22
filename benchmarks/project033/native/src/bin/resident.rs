//! Linux research driver. Each input line asks for another lint of the same path.
//! Write the complete report before acknowledging it on stderr.
use skfd_analysis_baseline::{run, Session, Stats};
use std::io::{self, BufRead, Write};
use std::path::PathBuf;
use std::time::Instant;

fn memory() -> io::Result<(u64, u64)> {
    let status = std::fs::read_to_string("/proc/self/status")?;
    let get = |field: &str| {
        status
            .lines()
            .find_map(|s| s.strip_prefix(field))
            .and_then(|s| s.split_whitespace().next()?.parse::<u64>().ok())
            .ok_or_else(|| io::Error::other("missing Linux process statistic"))
    };
    Ok((get("VmRSS:")?, get("VmHWM:")?))
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let mode = args.next().ok_or("expected mode")?;
    let path = PathBuf::from(args.next().ok_or("expected entry")?);
    let audit = args.next().map(PathBuf::from);
    if !matches!(mode.as_str(), "full" | "reuse" | "replace") || args.next().is_some() {
        return Err("expected full|reuse|replace FILE [AUDIT-DIRECTORY]".into());
    }
    let mut out = io::stdout().lock();
    let mut peak = 0;
    eprintln!("ready");
    let mut session = Session::default();
    for (index, line) in io::stdin().lock().lines().enumerate() {
        let line = line?;
        let targets: Vec<_> = line.split_whitespace().map(str::to_owned).collect();
        let (rss_before, _) = memory()?;
        let reset = std::fs::write("/proc/self/clear_refs", "5").is_ok();
        let start = Instant::now();
        let mut restored = Session::default();
        let current = if mode == "replace" {
            &mut restored
        } else {
            &mut session
        };
        let (mut result, stats) = if mode == "full" {
            (run(&path, &targets, false)?, None)
        } else if let Some(dir) = audit.as_ref() {
            let normalized = std::fs::read_to_string(&path)?
                .replace("\r\n", "\n")
                .replace('\r', "\n");
            let (result, stats, data) = current.inspect(
                path.canonicalize()?.to_str().ok_or("bad path")?,
                normalized,
                &targets,
            )?;
            if let Some(rows) = data {
                std::fs::write(dir.join(format!("{index}.rows")), rows)?;
            }
            (result, Some(stats))
        } else {
            let (result, stats) = current.lint(&path, &targets)?;
            (result, Some(stats))
        };
        if mode == "replace" {
            let swap = Instant::now();
            session = restored;
            result.stages[4] += swap.elapsed();
        }
        let stages = result.stages.map(|t| t.as_secs_f64());
        let status = result.status;
        out.write_all(result.bytes.as_bytes())?;
        out.flush()?;
        drop(result);
        let wall = start.elapsed().as_secs_f64();
        let (rss_after, high) = memory()?;
        peak = std::cmp::max(peak, high);
        let counters=stats.map_or_else(|| "null".to_owned(), |x| {
            let Stats { blocks,hits,reused_bytes,frames,proofs,total_frames,total_proofs,guards,scope_misses,
                  owner_misses,name_misses,duplicate_misses,resets,fallbacks }=x;
            format!(r#"{{"blocks":{blocks},"hits":{hits},"reused_bytes":{reused_bytes},"frames":{frames},"proofs":{proofs},"total_frames":{total_frames},"total_proofs":{total_proofs},"guards":{guards},"scope_misses":{scope_misses},"owner_misses":{owner_misses},"name_misses":{name_misses},"duplicate_misses":{duplicate_misses},"resets":{resets},"fallbacks":{fallbacks}}}"#)
        });
        eprintln!(
            r#"{{"counts":{counters},"status":{status},"stages_s":{stages:?},"wall_s":{wall},"rss_before_kib":{rss_before},"rss_after_kib":{rss_after},"high_kib":{high},"peak_kib":{peak},"reset":{reset}}}"#
        );
    }
    Ok(())
}
