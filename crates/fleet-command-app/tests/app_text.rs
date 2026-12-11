use fleet_command_app::{demo_snapshot, panels, render_all, run};
use fleet_command_views::PANEL_IDS;

fn args(v: &[&str]) -> Vec<String> {
    v.iter().map(|s| s.to_string()).collect()
}

#[test]
fn six_panels_in_order() {
    let ps = panels(&demo_snapshot());
    assert_eq!(ps.len(), 6);
    for (i, p) in ps.iter().enumerate() {
        assert_eq!(p.id, PANEL_IDS[i]);
    }
}

#[test]
fn every_panel_is_calm_sized() {
    for p in panels(&demo_snapshot()).iter() {
        assert!(p.lines.len() >= 1);
        assert!(p.lines.len() <= 12);
    }
}

#[test]
fn render_all_is_deterministic() {
    assert_eq!(render_all(&demo_snapshot()), render_all(&demo_snapshot()));
}

#[test]
fn render_all_joins_with_one_blank_line() {
    let ps = panels(&demo_snapshot());
    let mut parts: Vec<String> = Vec::new();
    for p in ps.iter() {
        parts.push(p.render_text());
    }
    assert_eq!(render_all(&demo_snapshot()), parts.join("\n"));
}

#[test]
fn no_args_and_text_print_everything() {
    let all = render_all(&demo_snapshot());
    assert_eq!(run(&args(&[])), (0, all.clone()));
    assert_eq!(run(&args(&["--text"])), (0, all));
}

#[test]
fn list_is_the_six_ids() {
    let (code, out) = run(&args(&["--list"]));
    assert_eq!(code, 0);
    assert_eq!(out, "board\noverview\ndispatch\ndecisions\nhealth\nthread\n");
}

#[test]
fn panel_health_matches_its_render() {
    let (code, out) = run(&args(&["--panel", "health"]));
    assert_eq!(code, 0);
    let ps = panels(&demo_snapshot());
    assert_eq!(out, ps[4].render_text());
}

#[test]
fn unknown_panel_exits_2() {
    let (code, out) = run(&args(&["--panel", "nope"]));
    assert_eq!(code, 2);
    assert!(out.contains("unknown panel: nope"));
    assert!(out.contains("overview"));
}

#[test]
fn help_exits_0_and_other_args_exit_2() {
    let (code, out) = run(&args(&["--help"]));
    assert_eq!(code, 0);
    assert!(out.contains("usage:"));
    assert_eq!(run(&args(&["--bogus"])).0, 2);
}

#[test]
fn golden_overview() {
    let want = "== Overview ==\n   initiative is active\ni  2/4 [##--]\n   queued 2, held 0, working 1, finished 1\n   draft 1: approved\n";
    assert_eq!(run(&args(&["--panel", "overview"])), (0, want.to_string()));
}
