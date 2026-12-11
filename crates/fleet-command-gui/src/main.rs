//! Thin GPUI window. The only file that imports gpui. Written blind: never compiled.
//! Every gpui-specific block is marked UNVERIFIED-GPUI.
#![forbid(unsafe_code)]

mod model;

use model::{key_to_command, tone_class, Command, Shell};
use std::time::Instant;

// UNVERIFIED-GPUI: imports
use gpui::{
    div, px, rgb, App, Application, Context, IntoElement, KeyDownEvent, ParentElement, Render,
    Styled, Window, WindowOptions,
};

fn colour(class: &str) -> u32 {
    match class {
        "info" => ACCENT,
        "warn" => 0xe0af68,
        "alert" => 0xf7768e,
        "done" => 0x9ece6a,
        _ => MUTED,
    }
}

const BACKGROUND: u32 = 0x1a1b26;
const ACCENT: u32 = 0x7aa2f7;
const MUTED: u32 = 0x9aa0a6;

struct View {
    shell: Shell,
    path: Option<String>,
    watch: Option<u64>,
    started: Instant,
    last_refresh: u64,
    show_help: bool,
    status: Option<String>,
}

// UNVERIFIED-GPUI: Render impl and element builder calls
impl Render for View {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let mut tabs = div().flex().flex_row().gap_4();
        let labels = self.shell.tab_labels();
        let mut i = 0;
        while i < labels.len() {
            let c = if i == self.shell.selected { ACCENT } else { MUTED };
            tabs = tabs.child(div().text_color(rgb(c)).child(format!("{} {}", i + 1, labels[i])));
            i += 1;
        }
        let mut body = div().flex().flex_col().gap_1();
        if let Some(e) = self.shell.error.as_ref() {
            body = body.child(div().text_color(rgb(colour("alert"))).child(e.clone()));
        }
        if self.show_help {
            for h in model::help_lines() {
                body = body.child(div().text_color(rgb(MUTED)).child(h));
            }
        } else if let Some(p) = self.shell.current() {
            let mut n = 0;
            for line in p.lines.iter() {
                let c = colour(tone_class(line.tone));
                let mark = if n == self.shell.cursor { "> " } else { "  " };
                body = body.child(div().text_color(rgb(c)).child(format!("{}{}", mark, line.text)));
                n += 1;
            }
        }
        let ago = self.now().saturating_sub(self.last_refresh);
        let mut footer = div().flex().flex_col();
        if let Some(e) = self.status.as_ref() {
            footer = footer.child(div().text_color(rgb(colour("alert"))).child(e.clone()));
        }
        footer = footer.child(div().text_color(rgb(MUTED)).child(if self.watch.is_some() {
            format!("refreshed {}s ago  (? help)", ago)
        } else {
            "r reloads, ? help (age shown only with --watch)".to_string()
        }));
        div()
            .flex()
            .flex_col()
            .gap_4()
            .size_full()
            .p(px(24.0))
            .bg(rgb(BACKGROUND))
            .font_family("monospace")
            .on_key_down(cx.listener(|this, ev: &KeyDownEvent, _window, cx| {
                let key = ev.keystroke.key.clone();
                match key_to_command(&key) {
                    Some(Command::Quit) => cx.quit(),
                    Some(Command::Refresh) => this.reload(),
                    Some(Command::Help) => this.show_help = !this.show_help,
                    Some(c) => {
                        this.shell.apply(c);
                    }
                    None => {}
                }
                cx.notify();
            }))
            .child(tabs)
            .child(body)
            .child(footer)
    }
}

fn fail_usage(msg: &str) -> ! {
    eprintln!("{}", msg);
    std::process::exit(2);
}

fn main() {
    let argv: Vec<String> = std::env::args().skip(1).collect();
    let opts = match model::parse_args(&argv) {
        Ok(o) => o,
        Err(e) => fail_usage(&e),
    };
    let text: Option<String> = match opts.snapshot_path.as_ref() {
        Some(path) => match std::fs::read_to_string(path) {
            Ok(t) => Some(t),
            Err(e) => fail_usage(&format!("cannot read {}: {}", path, e)),
        },
        None => None,
    };
    let mut load_error: Option<String> = None;
    let panels = match model::load_panels(text.as_deref()) {
        Ok(p) => p,
        Err(e) => {
            load_error = Some(e);
            Vec::new()
        }
    };
    let mut shell = Shell::new(panels);
    if let Some(id) = opts.start_panel.as_ref() {
        if load_error.is_none() && !shell.select_id(id) {
            load_error = Some(format!("unknown panel {}", id));
        }
    }
    shell.error = load_error;
    // UNVERIFIED-GPUI: application start-up, window creation and key handling
    Application::new().run(move |cx: &mut App| {
        let path = opts.snapshot_path.clone();
        let watch = opts.watch_seconds;
        let _ = cx.open_window(WindowOptions::default(), move |_window, cx| {
            cx.new(|cx| {
                // UNVERIFIED-GPUI: periodic timer task
                if let Some(secs) = watch {
                    cx.spawn(async move |this, cx| loop {
                        cx.background_executor().timer(std::time::Duration::from_secs(secs)).await;
                        let ok = this
                            .update(cx, |v: &mut View, cx| {
                                if model::refresh_due(v.now(), v.last_refresh, secs) {
                                    v.reload();
                                }
                                cx.notify();
                            })
                            .is_ok();
                        if !ok {
                            break;
                        }
                    })
                    .detach();
                }
                View {
                    shell: shell,
                    path: path,
                    watch: watch,
                    started: Instant::now(),
                    last_refresh: 0,
                    show_help: false,
                    status: None,
                }
            })
        });
    });
}

impl View {
    fn now(&self) -> u64 {
        self.started.elapsed().as_secs()
    }

    // The only file read after start-up: same error text as the initial read.
    fn reload(&mut self) {
        let text: Option<String> = match self.path.as_ref() {
            Some(path) => match std::fs::read_to_string(path) {
                Ok(t) => Some(t),
                Err(e) => {
                    self.status = Some(format!("cannot read {}: {}", path, e));
                    return;
                }
            },
            None => None,
        };
        match model::apply_reload(&self.shell, text.as_deref()) {
            Ok(next) => {
                self.shell = next;
                self.status = None;
            }
            Err(e) => self.status = Some(e),
        }
        self.last_refresh = self.now();
    }
}
