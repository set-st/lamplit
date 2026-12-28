//! Server panel: the services of docker-compose.yml with their state, what the pages answer, the logs of a service,
//! and the actions of tools/manage.sh (start, restart, stop, rebuild, deploy from git, the Android APK, https, the
//! login form of the https name: its users and passwords).
//! The binary lives in the repository root (`./manage`, built by GitHub Actions from `tui/`); it finds the project
//! next to itself. Everything it changes goes through tools/manage.sh, so the command line and the panel do the same.

use std::collections::VecDeque;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use ratatui::crossterm::event::{self, Event, KeyCode, KeyEventKind, KeyModifiers};
use ratatui::layout::{Alignment, Constraint, Layout, Rect};
use ratatui::style::{Color, Modifier, Style};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, BorderType, Cell, Clear, Paragraph, Row, Table, TableState, Wrap};
use ratatui::Frame;

const MAX_LINES: usize = 3000;
const DOCKER_ERR: &str = "✖ docker: ";   // the status line while docker does not answer

// ---------------------------------------------------------------- the project and its services

#[derive(Clone, Default)]
struct Svc {
    name: String,
    state: String,   // running, exited, restarting, … ("" = not created)
    status: String,  // "Up 5 hours"
    optional: bool,  // in a compose profile
}

#[derive(Clone)]
struct Check {
    name: String,
    ok: bool,
    detail: String,
}

fn root() -> PathBuf {
    // the binary sits in the repository root; fall back to the current folder (cargo run)
    let exe = std::env::current_exe().ok().and_then(|p| p.parent().map(|p| p.to_path_buf()));
    for dir in [exe, std::env::current_dir().ok()].into_iter().flatten() {
        for d in dir.ancestors() {
            if d.join("docker-compose.yml").exists() && d.join("tools/manage.sh").exists() {
                return d.to_path_buf();
            }
        }
    }
    std::env::current_dir().unwrap_or_default()
}

/// The output of a command; Err: why it failed (cannot start, or its exit status and the first line of its stderr).
fn run_checked(root: &PathBuf, cmd: &str, args: &[&str]) -> Result<String, String> {
    let o = Command::new(cmd)
        .args(args)
        .current_dir(root)
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("cannot run {}: {}", cmd, e))?;
    if o.status.success() {
        return Ok(String::from_utf8_lossy(&o.stdout).into_owned());
    }
    let err = String::from_utf8_lossy(&o.stderr);
    let first = err.lines().map(str::trim).find(|l| !l.is_empty()).unwrap_or("");
    Err(format!("{} {} failed ({}) {}", cmd, args.first().unwrap_or(&""), o.status, first).trim_end().to_string())
}

fn run(root: &PathBuf, cmd: &str, args: &[&str]) -> String {
    run_checked(root, cmd, args).unwrap_or_default()
}

/// The services with their state; Err: docker did not answer (the panel shows why in its status line).
fn services(root: &PathBuf) -> Result<Vec<Svc>, String> {
    let default: Vec<String> = run_checked(root, "docker", &["compose", "config", "--services"])?.lines().map(String::from).collect();
    let mut all: Vec<String> = run_checked(root, "docker", &["compose", "--profile", "*", "config", "--services"])?
        .lines()
        .map(String::from)
        .collect();
    all.sort_by_key(|s| (!default.contains(s), s.clone()));        // the default ones first, the optional ones after
    all.dedup();
    let ps = run_checked(root, "docker", &["compose", "--profile", "*", "ps", "-a", "--format", "{{.Service}}|{{.State}}|{{.Status}}"])?;
    Ok(all.into_iter()
        .map(|name| {
            let mut s = Svc { optional: !default.contains(&name), ..Default::default() };
            if let Some(l) = ps.lines().find(|l| l.split('|').next() == Some(name.as_str())) {
                let p: Vec<&str> = l.splitn(3, '|').collect();
                s.state = p.get(1).unwrap_or(&"").to_string();
                s.status = p.get(2).unwrap_or(&"").to_string();
            }
            s.name = name;
            s
        })
        .collect())
}

/// A plain HTTP/1.0 GET to nginx on this machine: (status code, milliseconds).
fn http(path: &str) -> Option<(u16, u128)> {
    let t = Instant::now();
    let addr = ("127.0.0.1", 8080).to_socket_addrs().ok()?.next()?;
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(3)).ok()?;
    s.set_read_timeout(Some(Duration::from_secs(6))).ok()?;
    write!(s, "GET {} HTTP/1.0\r\nHost: 127.0.0.1\r\nUser-Agent: manage\r\n\r\n", path).ok()?;
    let mut buf = [0u8; 64];
    let n = s.read(&mut buf).ok()?;
    let head = String::from_utf8_lossy(&buf[..n]);
    let code = head.split_whitespace().nth(1)?.parse().ok()?;
    Some((code, t.elapsed().as_millis()))
}

fn checks() -> Vec<Check> {
    let mut out: Vec<Check> = [("Library", "/books/"), ("Start page", "/"), ("Movies", "/movies/api/ping"), ("Tube", "/tube/"),
        ("Music", "/music/api/ping"), ("Music devices", "/music/api/out/devices")]
        .iter()
        .map(|(name, path)| match http(path) {
            Some((code, ms)) => Check { name: name.to_string(), ok: (200..400).contains(&code), detail: format!("{} · {} ms", code, ms) },
            None => Check { name: name.to_string(), ok: false, detail: "no answer".into() },
        })
        .collect();
    let port: u16 = std::env::var("VNC_PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(5900);
    let vnc = ("127.0.0.1", port)
        .to_socket_addrs()
        .ok()
        .and_then(|mut a| a.next())
        .map(|a| TcpStream::connect_timeout(&a, Duration::from_secs(2)).is_ok())
        .unwrap_or(false);
    out.push(Check { name: "VNC panel".into(), ok: vnc, detail: format!("port {}", port) });
    if let Some(c) = https_check() {
        out.push(c);
    }
    out
}

/// The certificate check (tools/manage.sh https status, its "certificate:" line), every 10 minutes; None without https.
fn https_check() -> Option<Check> {
    static CACHE: Mutex<Option<(Instant, Option<Check>)>> = Mutex::new(None);
    let root = root();
    if !root.join("certs/tls/https.conf").exists() {
        return None;
    }
    let mut c = CACHE.lock().unwrap();
    if let Some((t, v)) = c.as_ref() {
        if t.elapsed() < Duration::from_secs(600) {
            return v.clone();
        }
    }
    let out = run(&root, "bash", &["tools/manage.sh", "https", "status"]);
    let v = out.lines().find(|l| l.contains("certificate:")).map(|l| {
        let ok = l.starts_with('✔');
        let detail = l.split_once("certificate:").map(|(_, d)| d).unwrap_or("").trim();
        let detail = detail.split(" (").next().unwrap_or(detail);
        // "NAME, 87 days left" → "87 days · NAME" (the column is narrow); other lines as they are
        let detail = match detail.split_once(", ") {
            Some((name, rest)) if rest.ends_with(" days left") => format!("{} · {}", rest.trim_end_matches(" left"), name),
            _ => detail.replace(", ", " · "),
        };
        Check { name: "HTTPS".into(), ok, detail }
    });
    *c = Some((Instant::now(), v.clone()));
    v
}

// ---------------------------------------------------------------- background work

enum Msg {
    Status(Result<Vec<Svc>, String>, Vec<Check>, String),
    Out(String),
    Done(String, bool),
    Log(String, String),
    Plan(Vec<String>),
    Https(Vec<String>),
    Auth(Vec<String>),
}

/// Each line of `r` (invalid UTF-8 replaced, so one odd byte does not stop the reading and leave the writer blocked
/// on a full pipe) to `f`, until the end or until `f` returns false.
fn each_line(r: impl Read, mut f: impl FnMut(String) -> bool) {
    let mut r = BufReader::new(r);
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match r.read_until(b'\n', &mut buf) {
            Ok(0) | Err(_) => return,
            Ok(_) => {
                while matches!(buf.last(), Some(b'\n' | b'\r')) {
                    buf.pop();
                }
                if !f(String::from_utf8_lossy(&buf).into_owned()) {
                    return;
                }
            }
        }
    }
}

/// Run a command, its output (stdout and stderr) line by line into the output pane; `input` goes to its stdin
/// (the https token, so that it is not on the command line).
fn spawn_action(root: PathBuf, title: String, args: Vec<String>, input: Option<String>, tx: Sender<Msg>) {
    thread::spawn(move || {
        let _ = tx.send(Msg::Out(format!("$ tools/manage.sh {}", args.join(" "))));
        let child = Command::new("bash")
            .arg("-c")
            .arg("exec tools/manage.sh \"$@\" 2>&1")
            .arg("manage")
            .args(&args)
            .current_dir(&root)
            .stdin(if input.is_some() { Stdio::piped() } else { Stdio::null() })
            .stdout(Stdio::piped())
            .spawn();
        let ok = match child {
            Ok(mut c) => {
                if let (Some(mut i), Some(text)) = (c.stdin.take(), input) {
                    let _ = writeln!(i, "{}", text);
                }
                if let Some(out) = c.stdout.take() {
                    each_line(out, |line| {
                        let _ = tx.send(Msg::Out(strip_ansi(&line)));
                        true
                    });
                }
                c.wait().map(|s| s.success()).unwrap_or(false)
            }
            Err(e) => {
                let _ = tx.send(Msg::Out(format!("cannot run tools/manage.sh: {}", e)));
                false
            }
        };
        let _ = tx.send(Msg::Done(title, ok));
    });
}

fn strip_ansi(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut it = s.chars().peekable();
    while let Some(c) = it.next() {
        if c == '\u{1b}' {
            if it.peek() == Some(&'[') {
                it.next();
                for d in it.by_ref() {
                    if d.is_ascii_alphabetic() {
                        break;
                    }
                }
            }
        } else if c != '\r' {
            out.push(c);
        }
    }
    out
}

// ---------------------------------------------------------------- the panel

#[derive(PartialEq)]
enum Pane {
    Output,
    Logs,
}

enum Popup {
    None,
    Help,
    Confirm { title: String, lines: Vec<String>, args: Vec<String> },
    Https { lines: Vec<String> },
    Input { what: Ask, value: String },
    Auth { lines: Vec<String> },
    AuthInput { step: AuthStep, value: String },
}

#[derive(Clone, Copy, PartialEq)]
enum Ask {
    Token,
    Name,
}

#[derive(Clone)]
enum AuthStep {
    AddLogin,
    AddPass(String),
    SetLogin,
    SetPass(String),
    DelLogin,
}

struct App {
    root: PathBuf,
    svcs: Vec<Svc>,
    checks: Vec<Check>,
    head: String,
    table: TableState,
    out: VecDeque<String>,
    logs: VecDeque<String>,
    log_svc: String,
    pane: Pane,
    back: usize, // lines scrolled back from the end of the pane
    busy: Option<(String, Instant)>,
    popup: Popup,
    note: String,
    follower: Arc<Mutex<Option<Child>>>,
    tx: Sender<Msg>,
}

impl App {
    fn selected(&self) -> Option<&Svc> {
        self.table.selected().and_then(|i| self.svcs.get(i))
    }

    fn push_out(&mut self, l: String) {
        self.out.push_back(l);
        while self.out.len() > MAX_LINES {
            self.out.pop_front();
        }
    }

    fn action(&mut self, title: &str, args: &[&str]) {
        self.action_with(title, args, None);
    }

    fn action_with(&mut self, title: &str, args: &[&str], input: Option<String>) {
        if let Some((b, _)) = &self.busy {
            self.note = format!("busy: {}", b);
            return;
        }
        self.pane = Pane::Output;
        self.back = 0;
        self.push_out(String::new());
        self.busy = Some((title.to_string(), Instant::now()));
        spawn_action(self.root.clone(), title.to_string(), args.iter().map(|s| s.to_string()).collect(), input, self.tx.clone());
    }

    /// Follow the logs of the selected service (docker compose logs -f) in the logs pane.
    fn follow(&mut self) {
        self.stop_follow();
        let Some(svc) = self.selected().map(|s| s.name.clone()) else { return };
        self.logs.clear();
        self.log_svc = svc.clone();
        self.pane = Pane::Logs;
        self.back = 0;
        let child = Command::new("docker")
            .args(["compose", "--profile", "*", "logs", "-f", "--no-color", "--tail", "300", &svc])
            .current_dir(&self.root)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn();
        if let Ok(mut c) = child {
            let out = c.stdout.take();
            *self.follower.lock().unwrap() = Some(c);
            let tx = self.tx.clone();
            thread::spawn(move || {
                if let Some(out) = out {
                    each_line(out, |line| tx.send(Msg::Log(svc.clone(), strip_ansi(&line))).is_ok());
                }
            });
        }
    }

    fn stop_follow(&mut self) {
        if let Some(mut c) = self.follower.lock().unwrap().take() {
            let _ = c.kill();
            let _ = c.wait();
        }
    }

    fn handle(&mut self, m: Msg) {
        match m {
            Msg::Status(s, c, h) => {
                match s {
                    Ok(s) => {
                        self.svcs = s;
                        if self.note.starts_with(DOCKER_ERR) {
                            self.note = "? — keys".into();
                        }
                    }
                    // the last known list stays; the status line says why it is not current
                    Err(e) => {
                        if self.busy.is_none() {
                            self.note = format!("{}{}", DOCKER_ERR, e);
                        }
                    }
                }
                self.checks = c;
                self.head = h;
                if self.table.selected().is_none() && !self.svcs.is_empty() {
                    self.table.select(Some(0));
                }
            }
            Msg::Out(l) => self.push_out(l),
            Msg::Done(t, ok) => {
                let secs = self.busy.as_ref().map(|(_, s)| s.elapsed().as_secs()).unwrap_or(0);
                self.busy = None;
                self.note = format!("{} {} ({} s)", if ok { "✔" } else { "✖" }, t, secs);
                self.push_out(format!("── {} · {} ──", t, if ok { "done" } else { "failed" }));
            }
            Msg::Log(svc, l) => {
                if svc == self.log_svc {
                    self.logs.push_back(l);
                    while self.logs.len() > MAX_LINES {
                        self.logs.pop_front();
                    }
                }
            }
            Msg::Plan(lines) => {
                self.busy = None;
                let commits: Vec<String> = lines.iter().filter_map(|l| l.strip_prefix("C ").map(String::from)).collect();
                let steps: Vec<String> = lines
                    .iter()
                    .filter_map(|l| l.strip_prefix("P "))
                    .map(|p| match p.split_once(' ') {
                        Some(("up", _)) => "up -d       docker-compose.yml changed".to_string(),
                        Some(("apk", _)) => "apk         the Android app changed: fetch the APK once GitHub Actions built it".to_string(),
                        Some(("desktop", _)) => {
                            "desktop     the desktop app changed: tools/manage.sh desktop once GitHub Actions built it".to_string()
                        }
                        Some(("manage", _)) => "manage      this panel changed: GitHub Actions builds it, it comes with a later pull".to_string(),
                        Some((kind, svc)) => format!("{:<11} {}", kind, svc),
                        None => p.to_string(),
                    })
                    .collect();
                let notes: Vec<String> = lines.iter().filter_map(|l| l.strip_prefix("S ").map(String::from)).collect();
                if commits.is_empty() {
                    self.note = notes.first().cloned().unwrap_or_else(|| "nothing to deploy".into());
                    return;
                }
                let mut body = vec![format!("{} new commit(s):", commits.len())];
                body.extend(commits.iter().map(|c| format!("  {}", c)));
                body.push(String::new());
                body.push("Then:".into());
                if steps.is_empty() {
                    body.push("  nothing to restart (docs, tools)".into());
                }
                body.extend(steps.iter().map(|s| format!("  {}", s)));
                for n in notes {
                    body.push(String::new());
                    body.push(format!("▲ {}", n));
                }
                self.popup = Popup::Confirm { title: "Deploy from git".into(), lines: body, args: vec!["-y".into(), "deploy".into()] };
            }
            Msg::Https(lines) => {
                if let Popup::Https { .. } = self.popup {
                    self.popup = Popup::Https { lines };
                }
            }
            Msg::Auth(lines) => {
                if let Popup::Auth { .. } = self.popup {
                    self.popup = Popup::Auth { lines };
                }
            }
        }
    }

    /// The https window: what tools/manage.sh https status says, then t / i / r.
    fn open_https(&mut self) {
        self.popup = Popup::Https { lines: vec!["checking…".into()] };
        let (root, tx) = (self.root.clone(), self.tx.clone());
        thread::spawn(move || {
            let out = run(&root, "bash", &["tools/manage.sh", "https", "status"]);
            let _ = tx.send(Msg::Https(out.lines().map(strip_ansi).collect()));
        });
    }

    /// The login form window: tools/manage.sh auth status (users, state), then a / p / d / o / e / g.
    fn open_auth(&mut self) {
        self.popup = Popup::Auth { lines: vec!["checking…".into()] };
        let (root, tx) = (self.root.clone(), self.tx.clone());
        thread::spawn(move || {
            let out = run(&root, "bash", &["tools/manage.sh", "auth", "status"]);
            let _ = tx.send(Msg::Auth(out.lines().map(strip_ansi).collect()));
        });
    }

    fn https_name(&self) -> String {
        std::fs::read_to_string(self.root.join("certs/tls/https.conf"))
            .ok()
            .and_then(|c| c.split("/live/").nth(1).and_then(|r| r.split('/').next()).map(String::from))
            .unwrap_or_default()
    }

    fn ask_plan(&mut self) {
        if self.busy.is_some() {
            return;
        }
        self.busy = Some(("looking for updates".into(), Instant::now()));
        let (root, tx) = (self.root.clone(), self.tx.clone());
        thread::spawn(move || {
            let out = run(&root, "bash", &["tools/manage.sh", "plan"]);
            let _ = tx.send(Msg::Plan(out.lines().map(String::from).collect()));
        });
    }

    fn confirm(&mut self, title: &str, text: &str, args: &[&str]) {
        self.popup = Popup::Confirm { title: title.into(), lines: vec![text.into()], args: args.iter().map(|s| s.to_string()).collect() };
    }

    /// One key; false when the panel should close.
    fn key(&mut self, code: KeyCode, mods: KeyModifiers) -> bool {
        if let Popup::AuthInput { step, value } = &mut self.popup {
            let step = step.clone();
            let secret = matches!(step, AuthStep::AddPass(_) | AuthStep::SetPass(_));
            match code {
                KeyCode::Esc => self.popup = Popup::None,
                KeyCode::Backspace => {
                    value.pop();
                }
                KeyCode::Char('u') if mods.contains(KeyModifiers::CONTROL) => value.clear(),
                KeyCode::Char(c) if !c.is_control() && (secret || !c.is_whitespace())
                    && value.chars().count() < if secret { 128 } else { 64 } => value.push(c),
                KeyCode::Enter => {
                    let v = value.clone();
                    if secret {
                        if v.is_empty() {
                            return true;
                        }
                        let (login, title, args) = match step {
                            AuthStep::AddPass(login) => (login.clone(), format!("auth add {}", login), vec!["auth".into(), "add".into(), login]),
                            AuthStep::SetPass(login) => (login.clone(), format!("auth set {}", login), vec!["auth".into(), "set".into(), login]),
                            _ => unreachable!(),
                        };
                        let _ = login;
                        self.popup = Popup::None;
                        let a: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
                        self.action_with(&title, &a, Some(format!("{}\n{}", v, v)));
                    } else {
                        let v = v.trim().to_string();
                        if v.is_empty() {
                            return true;
                        }
                        match step {
                            AuthStep::AddLogin => self.popup = Popup::AuthInput { step: AuthStep::AddPass(v), value: String::new() },
                            AuthStep::SetLogin => self.popup = Popup::AuthInput { step: AuthStep::SetPass(v), value: String::new() },
                            AuthStep::DelLogin => {
                                self.popup = Popup::Confirm {
                                    title: "Delete user".into(),
                                    lines: vec![format!("Delete login '{}'? Its browser sessions are signed out.", v)],
                                    args: vec!["auth".into(), "del".into(), v],
                                };
                                return true;
                            }
                            _ => self.popup = Popup::None,
                        }
                    }
                }
                _ => {}
            }
            return true;
        }
        if let Popup::Auth { .. } = &self.popup {
            match code {
                KeyCode::Char('a') => self.popup = Popup::AuthInput { step: AuthStep::AddLogin, value: String::new() },
                KeyCode::Char('p') => self.popup = Popup::AuthInput { step: AuthStep::SetLogin, value: String::new() },
                KeyCode::Char('d') => self.popup = Popup::AuthInput { step: AuthStep::DelLogin, value: String::new() },
                KeyCode::Char('o') => {
                    self.popup = Popup::Confirm {
                        title: "Login form".into(),
                        lines: vec!["Turn the login form off? The accounts stay in certs/tls/auth-users.json.".into()],
                        args: vec!["auth".into(), "off".into()],
                    };
                }
                KeyCode::Char('e') => {
                    self.popup = Popup::None;
                    self.action("auth on", &["auth", "on"]);
                }
                KeyCode::Char('g') => self.open_auth(),
                _ => self.popup = Popup::None,
            }
            return true;
        }
        if let Popup::Input { what, value } = &mut self.popup {
            let what = *what;
            match code {
                KeyCode::Esc => self.popup = Popup::None,
                KeyCode::Backspace => {
                    value.pop();
                }
                KeyCode::Char('u') if mods.contains(KeyModifiers::CONTROL) => value.clear(),
                KeyCode::Char(c) if !c.is_whitespace() && value.chars().count() < 200 => value.push(c),
                KeyCode::Enter => {
                    let v = value.trim().to_string();
                    if v.is_empty() {
                        return true;
                    }
                    self.popup = Popup::None;
                    if what == Ask::Token {
                        self.action_with("https token", &["https", "token"], Some(v));
                    } else {
                        let v = v.to_lowercase();
                        let lines = vec![
                            format!("Get a certificate for {}?", v),
                            String::new(),
                            format!("  1. Cloudflare DNS: an A record {} → this server (DNS only),", v),
                            "     made only when there is none; an existing one is left as it is.".into(),
                            "  2. Let's Encrypt certificate through a DNS check (about a minute).".into(),
                            "  3. nginx gets https; COMPOSE_PROFILES=https in .env, so the".into(),
                            "     certbot service starts and renews it from now on.".into(),
                        ];
                        self.popup = Popup::Confirm { title: "HTTPS".into(), lines, args: vec!["https".into(), "issue".into(), v] };
                    }
                }
                _ => {}
            }
            return true;
        }
        if let Popup::Https { .. } = &self.popup {
            match code {
                KeyCode::Char('t') => self.popup = Popup::Input { what: Ask::Token, value: String::new() },
                KeyCode::Char('i') => self.popup = Popup::Input { what: Ask::Name, value: self.https_name() },
                KeyCode::Char('r') => {
                    self.popup = Popup::None;
                    self.action("https renew", &["https", "renew"]);
                }
                KeyCode::Char('g') => self.open_https(),
                _ => self.popup = Popup::None,
            }
            return true;
        }
        if let Popup::Confirm { args, title, .. } = &self.popup {
            match code {
                KeyCode::Char('y') | KeyCode::Char('Y') | KeyCode::Enter => {
                    let (args, title) = (args.clone(), title.clone());
                    self.popup = Popup::None;
                    let a: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
                    self.action(&title, &a);
                }
                _ => self.popup = Popup::None,
            }
            return true;
        }
        if let Popup::Help = self.popup {
            self.popup = Popup::None;
            return true;
        }
        let svc = self.selected().map(|s| s.name.clone()).unwrap_or_default();
        let n = self.svcs.len();
        match code {
            KeyCode::Char('q') | KeyCode::Esc => return false,
            KeyCode::Char('c') if mods.contains(KeyModifiers::CONTROL) => return false,
            KeyCode::Up | KeyCode::Char('k') => {
                let i = self.table.selected().unwrap_or(0);
                self.table.select(Some(if i == 0 { n.saturating_sub(1) } else { i - 1 }));
                if self.pane == Pane::Logs {
                    self.follow();
                }
            }
            KeyCode::Down | KeyCode::Char('j') => {
                let i = self.table.selected().unwrap_or(0);
                self.table.select(Some(if i + 1 >= n { 0 } else { i + 1 }));
                if self.pane == Pane::Logs {
                    self.follow();
                }
            }
            KeyCode::Char('r') | KeyCode::Enter if !svc.is_empty() => self.action(&format!("restart {}", svc), &["restart", &svc]),
            KeyCode::Char('u') if !svc.is_empty() => self.action(&format!("start {}", svc), &["up", &svc]),
            KeyCode::Char('s') if !svc.is_empty() => self.confirm("Stop", &format!("Stop {}?", svc), &["stop", &svc]),
            KeyCode::Char('b') if !svc.is_empty() => {
                self.confirm("Rebuild", &format!("Build the image of {} again and recreate the container?", svc), &["rebuild", &svc])
            }
            KeyCode::Char('A') => self.action("start all", &["up"]),
            KeyCode::Char('d') => self.ask_plan(),
            KeyCode::Char('p') => self.action("Android APK", &["apk"]),
            KeyCode::Char('T') => self.action("tests", &["test"]),
            KeyCode::Char('h') => self.open_https(),
            KeyCode::Char('a') => self.open_auth(),
            KeyCode::Char('l') | KeyCode::Tab => {
                if self.pane == Pane::Logs {
                    self.stop_follow();
                    self.pane = Pane::Output;
                    self.back = 0;
                } else {
                    self.follow();
                }
            }
            KeyCode::PageUp => self.back += 15,
            KeyCode::PageDown => self.back = self.back.saturating_sub(15),
            KeyCode::Home => self.back = usize::MAX / 2,
            KeyCode::End => self.back = 0,
            KeyCode::Char('?') | KeyCode::F(1) => self.popup = Popup::Help,
            _ => {}
        }
        true
    }
}

// ---------------------------------------------------------------- drawing

fn border(title: &str, accent: Color) -> Block<'static> {
    Block::bordered()
        .border_type(BorderType::Rounded)
        .border_style(Style::new().fg(accent))
        .title(Span::styled(format!(" {} ", title), Style::new().fg(Color::White).add_modifier(Modifier::BOLD)))
}

fn draw(f: &mut Frame, app: &mut App) {
    let [head, body, foot] = Layout::vertical([Constraint::Length(1), Constraint::Min(5), Constraint::Length(1)]).areas(f.area());
    let busy = match &app.busy {
        Some((b, t)) => {
            let spin = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"][(t.elapsed().as_millis() / 100 % 10) as usize];
            Span::styled(format!(" {} {} ", spin, b), Style::new().fg(Color::Black).bg(Color::Yellow))
        }
        None => Span::styled(format!(" {} ", app.note), Style::new().fg(Color::Gray)),
    };
    f.render_widget(
        Paragraph::new(Line::from(vec![
            Span::styled(" ▣ Server panel ", Style::new().fg(Color::Black).bg(Color::Cyan).add_modifier(Modifier::BOLD)),
            Span::styled(format!(" {} ", app.head), Style::new().fg(Color::Cyan)),
            busy,
        ])),
        head,
    );

    let [left, right] = Layout::horizontal([Constraint::Length(46), Constraint::Min(30)]).areas(body);
    let nchk = app.checks.len() as u16;
    let [svc_area, chk_area] = Layout::vertical([Constraint::Min(5), Constraint::Length(nchk + 2)]).areas(left);

    // services
    let rows: Vec<Row> = app
        .svcs
        .iter()
        .map(|s| {
            let (dot, col) = match s.state.as_str() {
                "running" => ("●", Color::Green),
                "restarting" => ("◐", Color::Yellow),
                "" => ("○", Color::DarkGray),
                _ => ("●", Color::Red),
            };
            let status = if s.state.is_empty() { "not created".to_string() } else { s.status.clone() };
            Row::new(vec![
                Cell::from(Span::styled(dot, Style::new().fg(col))),
                Cell::from(Span::styled(s.name.clone(), Style::new().fg(if s.optional { Color::Gray } else { Color::White }))),
                Cell::from(Span::styled(
                    format!("{}{}", status, if s.optional { " ·opt" } else { "" }),
                    Style::new().fg(Color::DarkGray),
                )),
            ])
        })
        .collect();
    let table = Table::new(rows, [Constraint::Length(2), Constraint::Length(15), Constraint::Min(10)])
        .block(border("Services", Color::Cyan))
        .row_highlight_style(Style::new().bg(Color::Rgb(30, 60, 70)).add_modifier(Modifier::BOLD))
        .highlight_symbol("▶ ");
    f.render_stateful_widget(table, svc_area, &mut app.table);

    // checks
    let lines: Vec<Line> = app
        .checks
        .iter()
        .map(|c| {
            let soon = c.name == "HTTPS"
                && c.detail.split_whitespace().next().and_then(|d| d.parse::<i64>().ok()).is_some_and(|d| d < 14);
            let (mark, col) = if soon { (" ▲ ", Color::Yellow) } else if c.ok { (" ✔ ", Color::Green) } else { (" ✖ ", Color::Red) };
            Line::from(vec![
                Span::styled(mark, Style::new().fg(col)),
                Span::styled(format!("{:<14}", c.name), Style::new().fg(Color::White)),
                Span::styled(c.detail.clone(), Style::new().fg(Color::DarkGray)),
            ])
        })
        .collect();
    f.render_widget(Paragraph::new(lines).block(border("Checks", Color::Cyan)), chk_area);

    // output or logs
    let (title, buf, accent) = match app.pane {
        Pane::Output => ("Output".to_string(), &app.out, Color::Magenta),
        Pane::Logs => (format!("Logs · {} · following", app.log_svc), &app.logs, Color::Green),
    };
    let h = right.height.saturating_sub(2) as usize;
    let total = buf.len();
    app.back = app.back.min(total.saturating_sub(h));
    let start = total.saturating_sub(h + app.back);
    let shown: Vec<Line> = buf
        .iter()
        .skip(start)
        .take(h)
        .map(|l| {
            let st = if l.starts_with("$ ") || l.starts_with("── ") {
                Style::new().fg(Color::Cyan)
            } else if l.contains('✖') || l.to_lowercase().contains("error") {
                Style::new().fg(Color::LightRed)
            } else if l.contains('✔') {
                Style::new().fg(Color::Green)
            } else {
                Style::new().fg(Color::Gray)
            };
            Line::styled(l.clone(), st)
        })
        .collect();
    let scroll = if app.back > 0 { format!(" ↑{} ", app.back) } else { String::new() };
    let empty = shown.is_empty();
    let mut p = Paragraph::new(shown).block(border(&title, accent).title_bottom(Line::from(scroll).alignment(Alignment::Right)));
    if empty && app.pane == Pane::Output {
        p = Paragraph::new(vec![
            Line::from(""),
            Line::styled("  What the actions print appears here.", Style::new().fg(Color::DarkGray)),
            Line::styled("  l / Tab: the logs of the selected service.", Style::new().fg(Color::DarkGray)),
        ])
        .block(border(&title, accent));
    }
    f.render_widget(p, right);

    // keys
    let k = |key: &'static str, what: &'static str| {
        vec![Span::styled(format!(" {} ", key), Style::new().fg(Color::Black).bg(Color::DarkGray)), Span::raw(format!(" {}  ", what))]
    };
    let mut keys = Vec::new();
    for (a, b) in [("↑↓", "select"), ("r", "restart"), ("u", "start"), ("s", "stop"), ("b", "rebuild"), ("l", "logs"), ("d", "deploy"),
                   ("A", "start all"), ("p", "APK"), ("h", "https"), ("a", "logins"), ("?", "help"), ("q", "quit")] {
        keys.extend(k(a, b));
    }
    f.render_widget(Paragraph::new(Line::from(keys)), foot);

    // pop-ups
    match &app.popup {
        Popup::None => {}
        Popup::Help => {
            let text = vec![
                "↑ ↓ / j k     choose a service",
                "r / Enter     restart it (mounted code: enough after editing reader/, tube/, media/, music/)",
                "u             start it          s   stop it (asks)",
                "b             build its image again and recreate it (after a Dockerfile change; asks)",
                "A             start all default services",
                "d             deploy from git: new commits and a plan, then pull and apply (asks)",
                "p             fetch the newest Android APK (GitHub CLI)",
                "T             run the Python tests (tests/, in a throwaway container)",
                "h             https: token, certificate, DNS name (t token, i issue, r renew, g refresh)",
                "a             login form of the https name: users and passwords (a add, p password, d delete, o off, e on, g refresh)",
                "l / Tab       follow the logs of the selected service / back to the output",
                "PgUp PgDn     scroll the pane      Home End   to the start / the end",
                "q / Esc       quit",
                "",
                "Every action runs tools/manage.sh, so the same works from the command line:",
                "tools/manage.sh status | restart svc | rebuild svc | deploy -y | logs svc | https | auth",
            ];
            popup(f, "Keys", text.into_iter().map(String::from).collect(), Color::Cyan, "any key closes");
        }
        Popup::Confirm { title, lines, .. } => popup(f, title, lines.clone(), Color::Yellow, "y / Enter: yes   any other key: no"),
        Popup::Https { lines } => {
            let mut body = lines.clone();
            body.push(String::new());
            body.push("t  save a Cloudflare API token (template “Edit zone DNS”)".into());
            body.push("i  get a certificate for a name (makes the DNS record)".into());
            body.push("r  renew now if due        g  check again".into());
            body.push(String::new());
            body.push("Step by step: README.md, “HTTPS (optional)”.".into());
            popup(f, "HTTPS", body, Color::Cyan, "t / i / r / g   any other key closes");
        }
        Popup::Auth { lines } => {
            let mut body = lines.clone();
            body.push(String::new());
            body.push("a  add a user (login and hidden password, at least 6 characters)".into());
            body.push("p  change a password        d  delete a user".into());
            body.push("o  turn the login form off (accounts stay)    e  turn it on".into());
            body.push("g  check again".into());
            body.push(String::new());
            body.push("Accounts: certs/tls/auth-users.json (PBKDF2 hashes only).".into());
            popup(f, "Login form", body, Color::Cyan, "a / p / d / o / e / g   any other key closes");
        }
        Popup::AuthInput { step, value } => {
            let secret = matches!(step, AuthStep::AddPass(_) | AuthStep::SetPass(_));
            let (title, prompt, shown) = match step {
                AuthStep::AddLogin => (
                    "Add user".to_string(),
                    "Login (letters, digits, . _ @ + -; starts with a letter or digit):".to_string(),
                    value.clone(),
                ),
                AuthStep::AddPass(login) => (
                    format!("Password · {}", login),
                    format!("Password for {} (input hidden, at least 6 characters):", login),
                    "•".repeat(value.chars().count()),
                ),
                AuthStep::SetLogin => (
                    "Change password".to_string(),
                    "Login whose password to change:".to_string(),
                    value.clone(),
                ),
                AuthStep::SetPass(login) => (
                    format!("Password · {}", login),
                    format!("New password for {} (input hidden, at least 6 characters):", login),
                    "•".repeat(value.chars().count()),
                ),
                AuthStep::DelLogin => (
                    "Delete user".to_string(),
                    "Login to delete:".to_string(),
                    value.clone(),
                ),
            };
            let _ = secret;
            popup(f, &title, vec![prompt, String::new(), format!("› {}▏", shown)], Color::Yellow, "Enter: go   Esc: cancel   Ctrl+U: clear");
        }
        Popup::Input { what, value } => {
            let (title, prompt, shown) = match what {
                Ask::Token => (
                    "Cloudflare API token",
                    "Paste the token (Cloudflare → My Profile → API Tokens → “Edit zone DNS”):",
                    "•".repeat(value.chars().count()),
                ),
                Ask::Name => ("Certificate", "The name, e.g. media.example.com (its domain must be in Cloudflare):", value.clone()),
            };
            popup(f, title, vec![prompt.into(), String::new(), format!("› {}▏", shown)], Color::Yellow, "Enter: go   Esc: cancel   Ctrl+U: clear");
        }
    }
}

fn popup(f: &mut Frame, title: &str, lines: Vec<String>, accent: Color, hint: &str) {
    let area = f.area();
    let w = (lines.iter().map(|l| l.chars().count()).max().unwrap_or(20) as u16 + 6).clamp(30, area.width.saturating_sub(4));
    let h = (lines.len() as u16 + 4).min(area.height.saturating_sub(2));
    let r = Rect { x: area.x + (area.width.saturating_sub(w)) / 2, y: area.y + (area.height.saturating_sub(h)) / 2, width: w, height: h };
    f.render_widget(Clear, r);
    let body: Vec<Line> = std::iter::once(Line::from(""))
        .chain(lines.into_iter().map(|l| Line::from(format!(" {}", l))))
        .collect();
    f.render_widget(
        Paragraph::new(body)
            .wrap(Wrap { trim: false })
            .block(border(title, accent).title_bottom(Line::from(format!(" {} ", hint)).alignment(Alignment::Right))),
        r,
    );
}

// ---------------------------------------------------------------- main

fn header(root: &PathBuf) -> String {
    let host = std::fs::read_to_string("/etc/hostname").unwrap_or_default().trim().to_string();
    let branch = run(root, "git", &["rev-parse", "--abbrev-ref", "HEAD"]).trim().to_string();
    let commit = run(root, "git", &["rev-parse", "--short", "HEAD"]).trim().to_string();
    format!("{} · {}@{}", host, branch, commit)
}

fn main() {
    let root = root();
    if std::env::args().any(|a| a == "-h" || a == "--help") {
        println!("Server panel for {}: run it without arguments. Keys are listed with ?.\nThe command-line twin: tools/manage.sh help", root.display());
        return;
    }
    let (tx, rx): (Sender<Msg>, Receiver<Msg>) = channel();
    {   // the state of the services and the checks, every 2 seconds
        let (root, tx) = (root.clone(), tx.clone());
        thread::spawn(move || loop {
            let m = Msg::Status(services(&root), checks(), header(&root));
            if tx.send(m).is_err() {
                break;
            }
            thread::sleep(Duration::from_secs(2));
        });
    }
    let mut app = App {
        root: root.clone(),
        svcs: Vec::new(),
        checks: Vec::new(),
        head: header(&root),
        table: TableState::default(),
        out: VecDeque::new(),
        logs: VecDeque::new(),
        log_svc: String::new(),
        pane: Pane::Output,
        back: 0,
        busy: None,
        popup: Popup::None,
        note: "? — keys".into(),
        follower: Arc::new(Mutex::new(None)),
        tx,
    };
    let mut terminal = ratatui::init();
    loop {
        while let Ok(m) = rx.try_recv() {
            app.handle(m);
        }
        if terminal.draw(|f| draw(f, &mut app)).is_err() {
            break;
        }
        if event::poll(Duration::from_millis(120)).unwrap_or(false) {
            if let Ok(Event::Key(k)) = event::read() {
                if k.kind == KeyEventKind::Press && !app.key(k.code, k.modifiers) {
                    break;
                }
            }
        }
    }
    app.stop_follow();
    ratatui::restore();
}
