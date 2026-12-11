use fleet_command_views::{Panel, Tone, PANEL_IDS};

#[test]
fn empty_panel_renders_placeholder() {
    let p = Panel::new("overview", "Overview");
    assert_eq!(p.render_text(), "== Overview ==\n(nothing to show)\n");
}

#[test]
fn one_line_of_each_tone() {
    let mut p = Panel::new("health", "Health");
    p.push(Tone::Calm, "a");
    p.push(Tone::Info, "b");
    p.push(Tone::Warn, "c");
    p.push(Tone::Alert, "d");
    p.push(Tone::Done, "e");
    assert_eq!(p.render_text(), "== Health ==\n   a\ni  b\n!  c\n!! d\nok e\n");
}

#[test]
fn panel_ids_match_stubs() {
    let ids = [
        fleet_command_views::board::PANEL_ID,
        fleet_command_views::overview::PANEL_ID,
        fleet_command_views::dispatch::PANEL_ID,
        fleet_command_views::decisions::PANEL_ID,
        fleet_command_views::health::PANEL_ID,
        fleet_command_views::thread::PANEL_ID,
    ];
    assert_eq!(PANEL_IDS, ids);
}
