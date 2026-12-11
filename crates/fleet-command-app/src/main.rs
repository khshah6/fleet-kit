fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let text = fleet_command_app::snapshot_arg_or_exit(&args);
    let (code, out) = fleet_command_app::run_with_snapshot(&args, text.as_deref());
    print!("{}", out);
    std::process::exit(code);
}
