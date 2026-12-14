//! lofi-ui — ratatui frontend for lofi-focus-tui.
//!
//! Talks to the `lofi-serve` control daemon over localhost HTTP. If the
//! daemon is not running, lofi-ui spawns one itself (unless `--no-spawn`)
//! and shuts it down again on exit.

mod api;
mod app;
mod theme;
mod ui;

use std::io::{self, Stdout};
use std::process::{Child, ExitCode, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Sender};
use std::sync::Arc;
use std::thread;
use std::time::Duration;

use crossterm::event::{self, DisableMouseCapture, EnableMouseCapture, Event, KeyEventKind};
use crossterm::execute;
use crossterm::terminal::{
    disable_raw_mode, enable_raw_mode, EnterAlternateScreen, LeaveAlternateScreen,
};
use ratatui::{backend::CrosstermBackend, Terminal};

use api::{Api, AudioMeter, Status};
use app::{App, Command, InMsg, ToastKind};

struct Args {
    url: String,
    spawn: bool,
    serve_cmd: String,
}

fn parse_args() -> Args {
    let mut args = Args {
        url: std::env::var("LOFI_UI_URL")
            .unwrap_or_else(|_| format!("http://127.0.0.1:{}", api_default_port())),
        spawn: true,
        serve_cmd: std::env::var("LOFI_SERVE_CMD").unwrap_or_else(|_| "lofi-serve".to_string()),
    };
    let mut iter = std::env::args().skip(1);
    while let Some(arg) = iter.next() {
        match arg.as_str() {
            "--url" => {
                if let Some(value) = iter.next() {
                    args.url = value;
                } else {
                    eprintln!("lofi-ui: --url needs a value");
                    std::process::exit(2);
                }
            }
            "--serve-cmd" => {
                if let Some(value) = iter.next() {
                    args.serve_cmd = value;
                } else {
                    eprintln!("lofi-ui: --serve-cmd needs a value");
                    std::process::exit(2);
                }
            }
            "--no-spawn" => args.spawn = false,
            "-h" | "--help" => {
                println!(
                    "lofi-ui — ratatui frontend for lofi-focus-tui\n\n\
                     usage: lofi-ui [--url URL] [--serve-cmd CMD] [--no-spawn]\n\n\
                     options:\n\
                     \x20 --url URL          daemon address (default: $LOFI_UI_URL \
                      or http://127.0.0.1:{})\n\
                     \x20 --serve-cmd CMD    command used to auto-start the daemon \
                      (default: $LOFI_SERVE_CMD or lofi-serve)\n\
                     \x20 --no-spawn         never start lofi-serve automatically\n\
                     \x20 -h, --help         print this help",
                    api_default_port()
                );
                std::process::exit(0);
            }
            other => {
                eprintln!("lofi-ui: unknown argument: {other}");
                std::process::exit(2);
            }
        }
    }
    args
}

fn api_default_port() -> u16 {
    std::env::var("LOFI_SERVE_PORT")
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(8791)
}

/// Parses host/port from a daemon URL like `http://127.0.0.1:8793` or
/// `localhost:8793`. Returns `(host, port)` — either may be `None` when the
/// URL omits it (the spawned daemon falls back to its own defaults).
fn parse_host_port(url: &str) -> (Option<String>, Option<u16>) {
    let trimmed = url.trim();
    if trimmed.is_empty() {
        return (None, None);
    }
    let without_scheme = match trimmed.split_once("://") {
        Some((_, rest)) => rest,
        None => trimmed,
    };
    let authority = without_scheme
        .split(['/', '?', '#'])
        .next()
        .unwrap_or(without_scheme);
    let authority = authority.rsplit('@').next().unwrap_or(authority);
    if let Some((host, port)) = authority.rsplit_once(':') {
        if let Ok(port_num) = port.parse::<u16>() {
            let host = if host.is_empty() {
                None
            } else {
                Some(host.to_string())
            };
            return (host, Some(port_num));
        }
        return (Some(authority.to_string()), None);
    }
    (Some(authority.to_string()), None)
}

fn ensure_daemon(args: &Args) -> Result<Option<Child>, String> {
    let api = Api::new(&args.url);
    if api.health().is_ok() {
        return Ok(None);
    }
    if !args.spawn {
        return Err(format!(
            "cannot reach lofi-serve at {} — start it with `lofi-serve` \
             (or point --url / $LOFI_UI_URL somewhere else)",
            args.url
        ));
    }
    let (host, port) = parse_host_port(&args.url);
    let mut command = std::process::Command::new(&args.serve_cmd);
    if let Some(host) = host {
        command.arg("--host").arg(host);
    }
    if let Some(port) = port {
        command.arg("--port").arg(port.to_string());
    }
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| {
            format!(
                "cannot start `{}`: {e} — set $LOFI_SERVE_CMD to its full path \
                 (e.g. .venv/bin/lofi-serve) or run lofi-serve manually",
                args.serve_cmd
            )
        })?;
    for _ in 0..120 {
        thread::sleep(Duration::from_millis(100));
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!("`{}` exited during startup ({status})", args.serve_cmd));
        }
        if api.health().is_ok() {
            return Ok(Some(child));
        }
    }
    Err(format!(
        "`{}` did not become ready at {} within 12s",
        args.serve_cmd, args.url
    ))
}

fn stop_daemon(api: &Api, mut child: Child) {
    let _ = api.shutdown();
    thread::sleep(Duration::from_millis(300));
    if let Ok(None) = child.try_wait() {
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn install_panic_hook() {
    let original = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        let _ = disable_raw_mode();
        let _ = execute!(io::stdout(), DisableMouseCapture, LeaveAlternateScreen);
        original(info);
    }));
}

fn restore_terminal() {
    let _ = disable_raw_mode();
    let _ = execute!(io::stdout(), DisableMouseCapture, LeaveAlternateScreen);
}

fn status_loop(api: Api, tx: Sender<InMsg>, stop: Arc<AtomicBool>) {
    while !stop.load(Ordering::Relaxed) {
        let message = match api.status() {
            Ok(status) => InMsg::Status(Ok(status)),
            Err(err) => InMsg::Status(Err(err)),
        };
        if tx.send(message).is_err() {
            break;
        }
        thread::sleep(Duration::from_millis(500));
    }
}

fn meter_loop(
    api: Api,
    tx: Sender<AudioMeter>,
    stop: Arc<AtomicBool>,
    is_playing: Arc<AtomicBool>,
    viz_active: Arc<AtomicBool>,
) {
    while !stop.load(Ordering::Relaxed) {
        // Poll /meter only while playback is live AND the visualizer is on:
        // with VizMode::Off there is nothing to draw, so the daemon is left
        // alone and this loop just idles at 200 ms.
        if is_playing.load(Ordering::Relaxed) && viz_active.load(Ordering::Relaxed) {
            if let Ok(meter) = api.meter(32, 64) {
                if tx.send(meter).is_err() {
                    break;
                }
            }
            thread::sleep(Duration::from_millis(45));
        } else {
            thread::sleep(Duration::from_millis(200));
        }
    }
}

fn run_status(result: Result<Status, String>) -> InMsg {
    match result {
        Ok(status) => InMsg::Status(Ok(status)),
        Err(err) => InMsg::Toast(format!("command failed: {err}"), ToastKind::Err),
    }
}

fn worker_loop(api: Api, rx: mpsc::Receiver<Command>, tx: Sender<InMsg>) {
    while let Ok(command) = rx.recv() {
        let message = match command {
            Command::Start(payload) => match api.start(&payload) {
                Ok(status) => {
                    let bg = status.is_background_generating();
                    let _ = tx.send(InMsg::Status(Ok(status)));
                    InMsg::Toast(
                        if bg {
                            "generating next track in background…".to_string()
                        } else {
                            "session started — planning prompt…".to_string()
                        },
                        ToastKind::Info,
                    )
                }
                Err(err) => InMsg::Toast(format!("start failed: {err}"), ToastKind::Err),
            },
            Command::PlayNext => run_status(api.play_next()),
            Command::CancelGeneration => run_status(api.cancel_generation()),
            Command::Pause => run_status(api.pause()),
            Command::Resume => run_status(api.resume()),
            Command::Stop => run_status(api.stop()),
            Command::Restart => run_status(api.restart()),
            Command::SetVizMode(mode) => match api.set_viz_mode(&mode) {
                // Ok(false): the daemon predates POST /ui/viz — keep the
                // local choice and stay quiet; that is not a failure.
                Ok(_) => InMsg::Idle,
                Err(err) => InMsg::Toast(format!("viz mode save failed: {err}"), ToastKind::Err),
            },
            Command::ToggleLoop => run_status(api.toggle_loop()),
            Command::Ping => run_status(api.status()),
            Command::Volume(delta) => run_status(api.volume(delta)),
            Command::Seek(seconds) => run_status(api.seek(seconds)),
            Command::ToggleFavorite => match api.toggle_favorite() {
                Ok((favorite, status)) => {
                    let _ = tx.send(InMsg::Status(Ok(status)));
                    InMsg::FavoriteToggled(favorite)
                }
                Err(err) => InMsg::Toast(format!("favorite failed: {err}"), ToastKind::Err),
            },
            Command::PlayHistory(session_id) => match api.play_history(&session_id) {
                Ok(status) => {
                    let _ = tx.send(InMsg::Status(Ok(status)));
                    let short: String = session_id.chars().take(8).collect();
                    InMsg::Toast(format!("playing saved {short}"), ToastKind::Ok)
                }
                Err(err) => {
                    InMsg::Toast(format!("could not play session: {err}"), ToastKind::Err)
                }
            },
            Command::Rerun(session_id, minutes) => match api.rerun(&session_id, minutes) {
                Ok((status, request)) => {
                    let _ = tx.send(InMsg::Status(Ok(status)));
                    let _ = tx.send(InMsg::RerunApplied(request));
                    let short: String = session_id.chars().take(8).collect();
                    InMsg::Toast(
                        format!("rerunning {short} at {minutes} minutes"),
                        ToastKind::Info,
                    )
                }
                Err(err) => {
                    InMsg::Toast(format!("could not rerun session: {err}"), ToastKind::Err)
                }
            },
            Command::Extend(session_id, minutes) => match api.extend(&session_id, minutes) {
                Ok((status, request)) => {
                    let _ = tx.send(InMsg::Status(Ok(status)));
                    let _ = tx.send(InMsg::RerunApplied(request));
                    let short: String = session_id.chars().take(8).collect();
                    InMsg::Toast(
                        format!("extending {short} → {minutes}m (keeping original clip)"),
                        ToastKind::Info,
                    )
                }
                Err(err) => {
                    InMsg::Toast(format!("could not extend clip: {err}"), ToastKind::Err)
                }
            },
            Command::Export(directory) => match api.export(&directory) {
                Ok(path) => {
                    let _ = tx.send(InMsg::Records(api.history(9).unwrap_or_default()));
                    InMsg::Toast(format!("exported → {path}"), ToastKind::Ok)
                }
                Err(err) => InMsg::Toast(format!("export failed: {err}"), ToastKind::Err),
            },
            Command::RefreshHistory => match api.history(9) {
                Ok(records) => InMsg::Records(records),
                Err(err) => InMsg::Toast(format!("history refresh failed: {err}"), ToastKind::Err),
            },
            Command::RefreshSkins => match api.skins() {
                Ok((skins, active)) => InMsg::Skins(skins, active),
                Err(err) => InMsg::Toast(format!("skin list failed: {err}"), ToastKind::Err),
            },
            Command::SelectSkin(skin_id) => match api.select_skin(&skin_id) {
                Ok(skin) => {
                    if let Ok((skins, active)) = api.skins() {
                        let _ = tx.send(InMsg::Skins(skins, active));
                    }
                    InMsg::SkinApplied(skin)
                }
                Err(err) => InMsg::Toast(format!("skin select failed: {err}"), ToastKind::Err),
            },
            Command::ImportSkin(path) => match api.import_skin(&path) {
                Ok(skin) => {
                    if let Ok((skins, active)) = api.skins() {
                        let _ = tx.send(InMsg::Skins(skins, active));
                    }
                    InMsg::SkinApplied(skin)
                }
                Err(err) => InMsg::Toast(format!("skin import failed: {err}"), ToastKind::Err),
            },
            Command::MuseumSearch(query) => match api.museum_search(&query, 20) {
                Ok(hits) => InMsg::SkinsSearched(query, hits),
                Err(err) => InMsg::Toast(format!("museum search failed: {err}"), ToastKind::Err),
            },
            Command::MuseumInstall(md5) => match api.museum_install(&md5) {
                Ok(skin) => {
                    if let Ok((skins, active)) = api.skins() {
                        let _ = tx.send(InMsg::Skins(skins, active));
                    }
                    InMsg::SkinApplied(skin)
                }
                Err(err) => InMsg::Toast(format!("skin install failed: {err}"), ToastKind::Err),
            },
        };
        let _ = tx.send(message);
        let _ = tx.send(InMsg::Idle);
    }
}

fn run(
    terminal: &mut Terminal<CrosstermBackend<Stdout>>,
    api: Api,
    options: api::OptionsPayload,
) -> io::Result<()> {
    let (status_tx, status_rx) = mpsc::channel();
    let (meter_tx, meter_rx) = mpsc::channel();
    let (cmd_tx, cmd_rx) = mpsc::channel();
    let (out_tx, out_rx) = mpsc::channel();
    let stop = Arc::new(AtomicBool::new(false));
    let is_playing = Arc::new(AtomicBool::new(false));

    let mut app = App::new(options);
    app.init_selection();
    let status_api = api.clone();
    let status_stop = Arc::clone(&stop);
    thread::spawn(move || status_loop(status_api, status_tx, status_stop));
    let meter_api = api.clone();
    let meter_stop = Arc::clone(&stop);
    let meter_playing = Arc::clone(&is_playing);
    let viz_active = Arc::new(AtomicBool::new(app.viz_meter_active()));
    let meter_viz = Arc::clone(&viz_active);
    thread::spawn(move || {
        meter_loop(meter_api, meter_tx, meter_stop, meter_playing, meter_viz)
    });
    let worker_api = api.clone();
    thread::spawn(move || worker_loop(worker_api, cmd_rx, out_tx));
    let _ = cmd_tx.send(Command::RefreshHistory);
    let _ = cmd_tx.send(Command::RefreshSkins);

    loop {
        while let Ok(message) = status_rx.try_recv() {
            match message {
                InMsg::Status(Ok(status)) => {
                    is_playing.store(status.state == "playing", Ordering::Relaxed);
                    app.apply_status(status);
                    if app.took_playback_transition() {
                        let _ = cmd_tx.send(Command::RefreshHistory);
                    }
                    if app.took_queue_transition() {
                        let _ = cmd_tx.send(Command::RefreshHistory);
                        let preset = app
                            .status
                            .queued_preset
                            .clone()
                            .unwrap_or_else(|| "track".to_string());
                        app.toast(
                            format!("up next ready: {preset} (press n to play)"),
                            ToastKind::Ok,
                        );
                    }
                }
                InMsg::Status(Err(err)) => app.status_err(err),
                _ => {}
            }
        }
        let mut latest_meter: Option<AudioMeter> = None;
        while let Ok(meter) = meter_rx.try_recv() {
            latest_meter = Some(meter);
        }
        if let Some(meter) = latest_meter {
            app.apply_meter(meter);
        }
        while let Ok(message) = out_rx.try_recv() {
            match message {
                InMsg::Status(Ok(status)) => {
                    is_playing.store(status.state == "playing", Ordering::Relaxed);
                    app.apply_status(status);
                }
                InMsg::Status(Err(err)) => app.status_err(err),
                InMsg::Records(records) => app.records = records,
                InMsg::Skins(skins, active) => app.apply_skins(skins, active),
                InMsg::SkinsSearched(query, hits) => app.apply_skin_search(query, hits),
                InMsg::SkinApplied(skin) => app.apply_skin(&skin, true),
                InMsg::Toast(msg, kind) => app.toast(msg, kind),
                InMsg::RerunApplied(request) => app.apply_rerun_request(&request),
                InMsg::FavoriteToggled(favorite) => app.toast(
                    if favorite { "starred session" } else { "removed star" },
                    ToastKind::Ok,
                ),
                InMsg::Idle => app.busy = false,
            }
        }
        app.expire_toasts();
        app.tick_visualizer();
        app.update_eq_snapshot();

        let poll_ms = if app.status.state == "playing" { 40 } else { 50 };
        if event::poll(Duration::from_millis(poll_ms))? {
            match event::read()? {
                Event::Key(key) if matches!(key.kind, KeyEventKind::Press | KeyEventKind::Repeat) => {
                    app.on_key(key, &cmd_tx);
                }
                Event::Mouse(mouse) => {
                    app.on_mouse(mouse, &cmd_tx);
                }
                _ => {}
            }
        }
        // Keep the meter-poll gate in sync whenever the viz mode may have
        // changed ('w', clicks on the visualizer or its keybar pill).
        viz_active.store(app.viz_meter_active(), Ordering::Relaxed);
        terminal.draw(|frame| ui::render(frame, &mut app))?;
        if app.should_quit {
            break;
        }
    }
    stop.store(true, Ordering::Relaxed);
    drop(cmd_tx);
    Ok(())
}

fn main() -> ExitCode {
    install_panic_hook();
    let args = parse_args();

    let daemon = match ensure_daemon(&args) {
        Ok(child) => child,
        Err(message) => {
            eprintln!("lofi-ui: {message}");
            return ExitCode::FAILURE;
        }
    };
    let api = Api::new(&args.url);
    let options = match api.options() {
        Ok(options) => options,
        Err(message) => {
            eprintln!("lofi-ui: cannot load options from {}: {message}", args.url);
            if let Some(child) = daemon {
                stop_daemon(&api, child);
            }
            return ExitCode::FAILURE;
        }
    };

    if let Err(err) = enable_raw_mode() {
        eprintln!("lofi-ui: cannot enter raw mode: {err}");
        return ExitCode::FAILURE;
    }
    if let Err(err) = execute!(io::stdout(), EnterAlternateScreen, EnableMouseCapture) {
        let _ = disable_raw_mode();
        eprintln!("lofi-ui: cannot enter alternate screen: {err}");
        return ExitCode::FAILURE;
    }
    let mut terminal = match Terminal::new(CrosstermBackend::new(io::stdout())) {
        Ok(terminal) => terminal,
        Err(err) => {
            restore_terminal();
            eprintln!("lofi-ui: cannot create terminal: {err}");
            if let Some(child) = daemon {
                stop_daemon(&api, child);
            }
            return ExitCode::FAILURE;
        }
    };
    let result = run(&mut terminal, api.clone(), options);
    restore_terminal();
    if let Some(child) = daemon {
        stop_daemon(&api, child);
    }
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("lofi-ui: {err}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::parse_host_port;

    #[test]
    fn parses_full_url_with_host_and_port() {
        assert_eq!(
            parse_host_port("http://127.0.0.1:8793"),
            (Some("127.0.0.1".to_string()), Some(8793))
        );
        assert_eq!(
            parse_host_port("https://gpu.test:9000/path"),
            (Some("gpu.test".to_string()), Some(9000))
        );
    }

    #[test]
    fn parses_bare_authority_with_port() {
        assert_eq!(
            parse_host_port("localhost:8791"),
            (Some("localhost".to_string()), Some(8791))
        );
    }

    #[test]
    fn host_without_port_returns_none_port() {
        assert_eq!(
            parse_host_port("http://127.0.0.1"),
            (Some("127.0.0.1".to_string()), None)
        );
    }

    #[test]
    fn empty_url_returns_nothing() {
        assert_eq!(parse_host_port(""), (None, None));
        assert_eq!(parse_host_port("   "), (None, None));
    }

    #[test]
    fn invalid_port_falls_back_to_host_only() {
        assert_eq!(
            parse_host_port("http://127.0.0.1:notaport"),
            (Some("127.0.0.1:notaport".to_string()), None)
        );
    }

    #[test]
    fn ipv6_authority_parses_port() {
        assert_eq!(
            parse_host_port("http://[::1]:8793"),
            (Some("[::1]".to_string()), Some(8793))
        );
    }
}
