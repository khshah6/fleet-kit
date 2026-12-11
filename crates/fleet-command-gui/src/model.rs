//! Pure shell model for the window: no GUI dependency.
use fleet_command_views::{Line, Panel, Tone};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Command {
    Next,
    Prev,
    Select(usize),
    Quit,
    Refresh,
    Down,
    Up,
    Help,
}

pub struct Shell {
    pub panels: Vec<Panel>,
    pub selected: usize,
    pub cursor: usize,
    pub error: Option<String>,
}

impl Shell {
    pub fn new(panels: Vec<Panel>) -> Shell {
        Shell { panels: panels, selected: 0, cursor: 0, error: None }
    }

    pub fn select_next(&mut self) {
        let n = self.panels.len();
        if n == 0 {
            self.selected = 0;
        } else {
            self.selected = (self.selected + 1) % n;
        }
        self.cursor = 0;
    }

    pub fn select_prev(&mut self) {
        let n = self.panels.len();
        if n == 0 {
            self.selected = 0;
        } else {
            self.selected = (self.selected + n - 1) % n;
        }
        self.cursor = 0;
    }

    pub fn select_id(&mut self, id: &str) -> bool {
        let mut i = 0;
        while i < self.panels.len() {
            if self.panels[i].id == id {
                self.selected = i;
                self.cursor = 0;
                return true;
            }
            i += 1;
        }
        false
    }

    pub fn current(&self) -> Option<&Panel> {
        self.panels.get(self.selected)
    }

    fn line_count(&self) -> usize {
        match self.current() {
            Some(p) => p.lines.len(),
            None => 0,
        }
    }

    pub fn cursor_down(&mut self) {
        let n = self.line_count();
        if n > 0 && self.cursor + 1 < n {
            self.cursor += 1;
        }
    }

    pub fn cursor_up(&mut self) {
        if self.cursor > 0 {
            self.cursor -= 1;
        }
    }

    pub fn selected_line(&self) -> Option<&Line> {
        match self.current() {
            Some(p) => p.lines.get(self.cursor),
            None => None,
        }
    }

    pub fn tab_labels(&self) -> Vec<String> {
        self.panels.iter().map(|p| p.title.clone()).collect()
    }

    pub fn apply(&mut self, c: Command) -> bool {
        match c {
            Command::Next => self.select_next(),
            Command::Prev => self.select_prev(),
            Command::Select(i) => {
                if i < self.panels.len() {
                    self.selected = i;
                    self.cursor = 0;
                }
            }
            Command::Down => self.cursor_down(),
            Command::Up => self.cursor_up(),
            Command::Quit => return false,
            // Refresh and Help need the file or the window: the caller handles them.
            _ => {}
        }
        true
    }
}

pub struct Options {
    pub snapshot_path: Option<String>,
    pub start_panel: Option<String>,
    pub watch_seconds: Option<u64>,
}

pub fn usage() -> String {
    "usage: fleet-command-gui [--snapshot <path>] [--panel <id>] [--watch <seconds>]".to_string()
}

pub fn parse_args(args: &[String]) -> Result<Options, String> {
    let mut opts = Options { snapshot_path: None, start_panel: None, watch_seconds: None };
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        if a == "--help" || a == "-h" {
            return Err(usage());
        }
        if a == "--snapshot" || a == "--panel" || a == "--watch" {
            if i + 1 >= args.len() {
                return Err(format!("{} needs a value\n{}", a, usage()));
            }
            let v = args[i + 1].clone();
            if a == "--snapshot" {
                opts.snapshot_path = Some(v);
            } else if a == "--watch" {
                match v.parse::<u64>() {
                    Ok(n) if n >= 1 && n <= 3600 => opts.watch_seconds = Some(n),
                    _ => return Err(format!("--watch needs 1..=3600 seconds\n{}", usage())),
                }
            } else {
                opts.start_panel = Some(v);
            }
            i += 2;
        } else {
            return Err(format!("unknown option {}\n{}", a, usage()));
        }
    }
    Ok(opts)
}

pub fn load_panels(snapshot_text: Option<&str>) -> Result<Vec<Panel>, String> {
    match snapshot_text {
        None => Ok(fleet_command_app::panels(&fleet_command_app::demo_snapshot())),
        Some(t) => match fleet_command_app::snapshot_json::snapshot_from_json(t) {
            Ok(s) => Ok(fleet_command_app::panels(&s)),
            Err(e) => Err(e),
        },
    }
}

pub fn refresh_due(now_secs: u64, last_secs: u64, interval: u64) -> bool {
    if interval == 0 {
        return false;
    }
    now_secs.saturating_sub(last_secs) >= interval
}

pub fn apply_reload(shell: &Shell, snapshot_text: Option<&str>) -> Result<Shell, String> {
    let panels = load_panels(snapshot_text)?;
    let mut next = Shell::new(panels);
    if let Some(old) = shell.current() {
        let id = old.id;
        if next.select_id(id) {
            let n = next.line_count();
            next.cursor = if n == 0 { 0 } else if shell.cursor < n { shell.cursor } else { n - 1 };
        }
    }
    Ok(next)
}

pub fn help_lines() -> Vec<String> {
    let mut labels: Vec<&str> = Vec::new();
    let mut keys: Vec<Vec<&str>> = Vec::new();
    for k in KEYS.iter() {
        match labels.iter().position(|l| *l == k.2) {
            Some(i) => keys[i].push(k.0),
            None => {
                labels.push(k.2);
                keys.push(vec![k.0]);
            }
        }
    }
    let mut out = Vec::new();
    let mut i = 0;
    while i < labels.len() {
        out.push(format!("{}   {}", keys[i].join(" / "), labels[i]));
        i += 1;
    }
    out
}

pub fn tone_class(t: Tone) -> &'static str {
    match t {
        Tone::Calm => "calm",
        Tone::Info => "info",
        Tone::Warn => "warn",
        Tone::Alert => "alert",
        Tone::Done => "done",
    }
}

// One table drives both key_to_command and help_lines: (key, command, label).
const KEYS: &[(&str, Command, &str)] = &[
    ("tab", Command::Next, "next panel"),
    ("right", Command::Next, "next panel"),
    ("l", Command::Next, "next panel"),
    ("shift-tab", Command::Prev, "previous panel"),
    ("left", Command::Prev, "previous panel"),
    ("h", Command::Prev, "previous panel"),
    ("1", Command::Select(0), "select panel by number"),
    ("2", Command::Select(1), "select panel by number"),
    ("3", Command::Select(2), "select panel by number"),
    ("4", Command::Select(3), "select panel by number"),
    ("5", Command::Select(4), "select panel by number"),
    ("6", Command::Select(5), "select panel by number"),
    ("down", Command::Down, "cursor down"),
    ("j", Command::Down, "cursor down"),
    ("up", Command::Up, "cursor up"),
    ("k", Command::Up, "cursor up"),
    ("r", Command::Refresh, "refresh now"),
    ("?", Command::Help, "toggle this help"),
    ("q", Command::Quit, "quit"),
];

pub fn key_to_command(key: &str) -> Option<Command> {
    for k in KEYS.iter() {
        if k.0 == key {
            return Some(k.1);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shell(n: usize) -> Shell {
        let ids = ["overview", "dispatch", "decisions", "health", "thread"];
        let mut v = Vec::new();
        let mut i = 0;
        while i < n {
            v.push(Panel::new(ids[i], ids[i]));
            i += 1;
        }
        Shell::new(v)
    }

    #[test]
    fn starts_at_zero() {
        assert_eq!(shell(3).selected, 0);
    }

    #[test]
    fn next_wraps() {
        let mut s = shell(3);
        s.select_next();
        s.select_next();
        s.select_next();
        assert_eq!(s.selected, 0);
    }

    #[test]
    fn prev_wraps() {
        let mut s = shell(3);
        s.select_prev();
        assert_eq!(s.selected, 2);
    }

    #[test]
    fn empty_never_out_of_range() {
        let mut s = shell(0);
        s.select_next();
        s.select_prev();
        assert_eq!(s.selected, 0);
        assert!(s.current().is_none());
    }

    #[test]
    fn select_id_found_and_missing() {
        let mut s = shell(5);
        assert!(s.select_id("health"));
        assert_eq!(s.selected, 3);
        assert!(!s.select_id("nope"));
        assert_eq!(s.selected, 3);
    }

    #[test]
    fn tab_labels_are_titles() {
        assert_eq!(shell(2).tab_labels(), vec!["overview".to_string(), "dispatch".to_string()]);
    }

    #[test]
    fn tone_classes_are_stable() {
        assert_eq!(tone_class(Tone::Calm), "calm");
        assert_eq!(tone_class(Tone::Info), "info");
        assert_eq!(tone_class(Tone::Warn), "warn");
        assert_eq!(tone_class(Tone::Alert), "alert");
        assert_eq!(tone_class(Tone::Done), "done");
    }

    #[test]
    fn keys_map_to_commands() {
        assert_eq!(key_to_command("tab"), Some(Command::Next));
        assert_eq!(key_to_command("h"), Some(Command::Prev));
        assert_eq!(key_to_command("3"), Some(Command::Select(2)));
        assert_eq!(key_to_command("q"), Some(Command::Quit));
        assert_eq!(key_to_command("z"), None);
    }

    #[test]
    fn select_command_out_of_range_is_ignored() {
        let mut s = shell(2);
        assert!(s.apply(Command::Select(4)));
        assert_eq!(s.selected, 0);
        assert!(!s.apply(Command::Quit));
    }

    fn args(v: &[&str]) -> Vec<String> {
        v.iter().map(|x| x.to_string()).collect()
    }

    #[test]
    fn parse_no_args_is_empty() {
        let r = parse_args(&args(&[]));
        assert!(r.is_ok());
        if let Ok(o) = r {
            assert!(o.snapshot_path.is_none());
            assert!(o.start_panel.is_none());
        }
    }

    #[test]
    fn parse_snapshot_and_panel() {
        let r = parse_args(&args(&["--snapshot", "a.json", "--panel", "health"]));
        assert!(r.is_ok());
        if let Ok(o) = r {
            assert_eq!(o.snapshot_path, Some("a.json".to_string()));
            assert_eq!(o.start_panel, Some("health".to_string()));
        }
    }

    #[test]
    fn parse_missing_value_is_err() {
        assert!(parse_args(&args(&["--snapshot"])).is_err());
        assert!(parse_args(&args(&["--panel"])).is_err());
    }

    #[test]
    fn parse_unknown_option_is_err_with_usage() {
        match parse_args(&args(&["--bogus"])) {
            Ok(_) => assert!(false),
            Err(e) => assert!(e.contains("usage:")),
        }
    }

    #[test]
    fn parse_help_is_usage_err() {
        match parse_args(&args(&["--help"])) {
            Ok(_) => assert!(false),
            Err(e) => assert_eq!(e, usage()),
        }
    }

    #[test]
    fn load_none_gives_demo_panels() {
        let r = load_panels(None);
        assert!(r.is_ok());
        if let Ok(p) = r {
            assert!(!p.is_empty());
        }
    }

    #[test]
    fn load_bad_snapshot_is_err_not_panic() {
        assert!(load_panels(Some("not json")).is_err());
        assert!(load_panels(Some("")).is_err());
    }

    #[test]
    fn load_round_trips_demo_snapshot() {
        let text = fleet_command_app::snapshot_json::snapshot_to_json(&fleet_command_app::demo_snapshot());
        let r = load_panels(Some(text.as_str()));
        assert!(r.is_ok());
        if let (Ok(a), Ok(b)) = (r, load_panels(None)) {
            assert_eq!(a.len(), b.len());
        }
    }

    #[test]
    fn start_panel_selects_known_id_and_rejects_unknown() {
        let r = load_panels(None);
        assert!(r.is_ok());
        if let Ok(p) = r {
            let mut s = Shell::new(p);
            assert!(s.select_id("health"));
            assert!(!s.select_id("nope"));
        }
    }

    fn lined(n: usize) -> Shell {
        let mut a = Panel::new("overview", "overview");
        let mut i = 0;
        while i < n {
            a.push(Tone::Calm, "x");
            i += 1;
        }
        let b = Panel::new("health", "health");
        Shell::new(vec![a, b])
    }

    #[test]
    fn watch_parses_in_range() {
        let r = parse_args(&args(&["--watch", "5"]));
        assert!(r.is_ok());
        if let Ok(o) = r {
            assert_eq!(o.watch_seconds, Some(5));
        }
    }

    #[test]
    fn watch_rejects_bad_values() {
        assert!(parse_args(&args(&["--watch", "0"])).is_err());
        assert!(parse_args(&args(&["--watch", "3601"])).is_err());
        assert!(parse_args(&args(&["--watch", "abc"])).is_err());
        assert!(parse_args(&args(&["--watch"])).is_err());
    }

    #[test]
    fn watch_default_is_none() {
        if let Ok(o) = parse_args(&args(&[])) {
            assert!(o.watch_seconds.is_none());
        }
    }

    #[test]
    fn refresh_due_basic() {
        assert!(!refresh_due(10, 5, 10));
        assert!(refresh_due(15, 5, 10));
        assert!(refresh_due(16, 5, 10));
    }

    #[test]
    fn refresh_due_clock_backwards_is_false() {
        assert!(!refresh_due(1, 100, 5));
    }

    #[test]
    fn refresh_due_zero_interval_never() {
        assert!(!refresh_due(100, 0, 0));
    }

    #[test]
    fn cursor_moves_and_clamps() {
        let mut s = lined(3);
        s.cursor_down();
        s.cursor_down();
        s.cursor_down();
        assert_eq!(s.cursor, 2);
        s.cursor_up();
        s.cursor_up();
        s.cursor_up();
        assert_eq!(s.cursor, 0);
    }

    #[test]
    fn cursor_on_empty_panel_is_safe() {
        let mut s = shell(0);
        s.cursor_down();
        s.cursor_up();
        assert_eq!(s.cursor, 0);
        assert!(s.selected_line().is_none());
        let mut t = lined(0);
        t.cursor_down();
        assert_eq!(t.cursor, 0);
    }

    #[test]
    fn selected_line_follows_cursor() {
        let mut s = lined(2);
        assert!(s.selected_line().is_some());
        s.cursor_down();
        assert_eq!(s.cursor, 1);
        assert!(s.selected_line().is_some());
    }

    #[test]
    fn selection_change_resets_cursor() {
        let mut s = lined(3);
        s.cursor_down();
        s.select_next();
        assert_eq!(s.cursor, 0);
        s.select_prev();
        s.cursor_down();
        assert!(s.select_id("health"));
        assert_eq!(s.cursor, 0);
        s.apply(Command::Select(0));
        assert_eq!(s.cursor, 0);
    }

    #[test]
    fn new_keys_map() {
        assert_eq!(key_to_command("r"), Some(Command::Refresh));
        assert_eq!(key_to_command("down"), Some(Command::Down));
        assert_eq!(key_to_command("j"), Some(Command::Down));
        assert_eq!(key_to_command("up"), Some(Command::Up));
        assert_eq!(key_to_command("k"), Some(Command::Up));
        assert_eq!(key_to_command("?"), Some(Command::Help));
    }

    #[test]
    fn old_keys_unchanged() {
        assert_eq!(key_to_command("right"), Some(Command::Next));
        assert_eq!(key_to_command("left"), Some(Command::Prev));
        assert_eq!(key_to_command("6"), Some(Command::Select(5)));
    }

    #[test]
    fn apply_moves_cursor() {
        let mut s = lined(3);
        assert!(s.apply(Command::Down));
        assert_eq!(s.cursor, 1);
        assert!(s.apply(Command::Up));
        assert_eq!(s.cursor, 0);
        assert!(s.apply(Command::Help));
        assert!(s.apply(Command::Refresh));
    }

    #[test]
    fn help_lists_every_key_in_ascii() {
        let h = help_lines().join("\n");
        assert!(h.is_ascii());
        for k in ["tab", "shift-tab", "down", "up", "r ", "?", "q "] {
            assert!(h.contains(k), "{}", k);
        }
        assert_eq!(help_lines(), help_lines());
    }

    #[test]
    fn reload_keeps_panel_and_clamps_cursor() {
        let mut s = Shell::new(load_panels(None).unwrap_or_default());
        assert!(s.select_id("health"));
        s.cursor = 100000;
        let r = apply_reload(&s, None);
        assert!(r.is_ok());
        if let Ok(n) = r {
            assert_eq!(n.current().map(|p| p.id), Some("health"));
            assert!(n.cursor < 100000);
        }
    }

    #[test]
    fn reload_error_returns_text_and_keeps_old() {
        let mut s = lined(2);
        s.cursor_down();
        let r = apply_reload(&s, Some("not json"));
        assert!(r.is_err());
        assert_eq!(s.cursor, 1);
        assert_eq!(s.panels.len(), 2);
    }

    #[test]
    fn reload_missing_panel_falls_back_to_first() {
        let s = Shell::new(vec![Panel::new("zzz", "zzz")]);
        let r = apply_reload(&s, None);
        assert!(r.is_ok());
        if let Ok(n) = r {
            assert_eq!(n.selected, 0);
            assert_eq!(n.cursor, 0);
        }
    }
}
