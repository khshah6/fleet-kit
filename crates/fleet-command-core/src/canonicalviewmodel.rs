//! CanonicalViewModel: port of fsm/FleetCommandFsm/CanonicalViewModel.lean.
//! The Lean file is the source of truth; the JSON encoding is documented in its header.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Repo {
    WebApp,
    ApiCore,
    DataPipe,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stage {
    Queued,
    Running,
    Blocked,
    Done,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Worker {
    pub wid: i64,
    pub stage: Stage,
    pub repo: Repo,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Initiative {
    pub iid: i64,
    pub cid: i64,
    pub workers: Vec<Worker>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Model {
    pub initiatives: Vec<Initiative>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum View {
    Home,
    Graph,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Ui {
    pub view: View,
    pub focus: Option<i64>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct State {
    pub model: Model,
    pub ui: Ui,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Attention {
    Calm,
    NeedsYou,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Card {
    pub iid: i64,
    pub workers: i64,
    pub blocked: i64,
    pub done: i64,
    pub attention: Attention,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Edge {
    InitCaretaker { iid: i64, cid: i64 },
    CaretakerWorker { cid: i64, wid: i64, stage: Stage },
    WorkerRepo { wid: i64, repo: Repo },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Action {
    ShowHome,
    ShowGraph { iid: i64 },
    Load { model: Model },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    HomeView { cards: Vec<Card> },
    GraphView { edges: Vec<Edge> },
    NotFound { iid: i64 },
}

pub fn blocked_count(ws: &[Worker]) -> i64 {
    ws.iter().filter(|w| w.stage == Stage::Blocked).count() as i64
}

pub fn done_count(ws: &[Worker]) -> i64 {
    ws.iter().filter(|w| w.stage == Stage::Done).count() as i64
}

pub fn card(x: &Initiative) -> Card {
    let b = blocked_count(&x.workers);
    Card {
        iid: x.iid,
        workers: x.workers.len() as i64,
        blocked: b,
        done: done_count(&x.workers),
        attention: if b == 0 { Attention::Calm } else { Attention::NeedsYou },
    }
}

pub fn home(m: &Model) -> Vec<Card> {
    m.initiatives.iter().map(card).collect()
}

pub fn graph_edges(x: &Initiative) -> Vec<Edge> {
    let mut out = vec![Edge::InitCaretaker { iid: x.iid, cid: x.cid }];
    for w in x.workers.iter() {
        out.push(Edge::CaretakerWorker { cid: x.cid, wid: w.wid, stage: w.stage });
        out.push(Edge::WorkerRepo { wid: w.wid, repo: w.repo });
    }
    out
}

pub fn find_init(iid: i64, xs: &[Initiative]) -> Option<&Initiative> {
    xs.iter().find(|x| x.iid == iid)
}

pub fn step(s: &State, a: &Action) -> (State, Vec<Effect>) {
    match a {
        Action::ShowHome => (
            State { model: s.model.clone(), ui: Ui { view: View::Home, focus: None } },
            vec![Effect::HomeView { cards: home(&s.model) }],
        ),
        Action::ShowGraph { iid } => match find_init(*iid, &s.model.initiatives) {
            None => (s.clone(), vec![Effect::NotFound { iid: *iid }]),
            Some(x) => (
                State { model: s.model.clone(), ui: Ui { view: View::Graph, focus: Some(*iid) } },
                vec![Effect::GraphView { edges: graph_edges(x) }],
            ),
        },
        Action::Load { model } => (
            State { model: model.clone(), ui: Ui { view: View::Home, focus: None } },
            vec![Effect::HomeView { cards: home(model) }],
        ),
    }
}

// ---------- JSON encoding ----------

fn field<'a>(j: &'a Json, k: &str) -> Result<&'a Json, String> {
    match j.get(k) {
        Some(v) => Ok(v),
        None => Err(format!("missing field {}", k)),
    }
}

fn nat(j: &Json, k: &str) -> Result<i64, String> {
    match field(j, k)?.as_i64() {
        Some(n) if n >= 0 => Ok(n),
        _ => Err(format!("field {} is not a natural number", k)),
    }
}

fn text<'a>(j: &'a Json, k: &str) -> Result<&'a str, String> {
    match field(j, k)?.as_str() {
        Some(s) => Ok(s),
        None => Err(format!("field {} is not a string", k)),
    }
}

fn list<'a>(j: &'a Json, k: &str) -> Result<&'a Vec<Json>, String> {
    match field(j, k)?.as_arr() {
        Some(a) => Ok(a),
        None => Err(format!("field {} is not an array", k)),
    }
}

fn repo_from(s: &str) -> Result<Repo, String> {
    match s {
        "acme/web-app" => Ok(Repo::WebApp),
        "acme/api-core" => Ok(Repo::ApiCore),
        "acme/data-pipe" => Ok(Repo::DataPipe),
        _ => Err(format!("unknown repo {}", s)),
    }
}

fn repo_to(r: Repo) -> &'static str {
    match r {
        Repo::WebApp => "acme/web-app",
        Repo::ApiCore => "acme/api-core",
        Repo::DataPipe => "acme/data-pipe",
    }
}

fn stage_from(s: &str) -> Result<Stage, String> {
    match s {
        "queued" => Ok(Stage::Queued),
        "running" => Ok(Stage::Running),
        "blocked" => Ok(Stage::Blocked),
        "done" => Ok(Stage::Done),
        _ => Err(format!("unknown stage {}", s)),
    }
}

fn stage_to(s: Stage) -> &'static str {
    match s {
        Stage::Queued => "queued",
        Stage::Running => "running",
        Stage::Blocked => "blocked",
        Stage::Done => "done",
    }
}

fn worker_from(j: &Json) -> Result<Worker, String> {
    Ok(Worker {
        wid: nat(j, "wid")?,
        stage: stage_from(text(j, "stage")?)?,
        repo: repo_from(text(j, "repo")?)?,
    })
}

fn initiative_from(j: &Json) -> Result<Initiative, String> {
    let mut ws = Vec::new();
    for w in list(j, "workers")?.iter() {
        ws.push(worker_from(w)?);
    }
    Ok(Initiative { iid: nat(j, "iid")?, cid: nat(j, "cid")?, workers: ws })
}

pub fn model_from_json(j: &Json) -> Result<Model, String> {
    let mut xs = Vec::new();
    for x in list(j, "initiatives")?.iter() {
        xs.push(initiative_from(x)?);
    }
    Ok(Model { initiatives: xs })
}

fn worker_to(w: &Worker) -> Json {
    Json::obj(vec![
        ("repo", Json::str(repo_to(w.repo))),
        ("stage", Json::str(stage_to(w.stage))),
        ("wid", Json::Int(w.wid)),
    ])
}

fn initiative_to(x: &Initiative) -> Json {
    Json::obj(vec![
        ("cid", Json::Int(x.cid)),
        ("iid", Json::Int(x.iid)),
        ("workers", Json::arr(x.workers.iter().map(worker_to).collect())),
    ])
}

pub fn model_to_json(m: &Model) -> Json {
    Json::obj(vec![("initiatives", Json::arr(m.initiatives.iter().map(initiative_to).collect()))])
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    let model = model_from_json(field(j, "model")?)?;
    let ui = field(j, "ui")?;
    let view = match text(ui, "view")? {
        "home" => View::Home,
        "graph" => View::Graph,
        other => return Err(format!("unknown view {}", other)),
    };
    let focus = match field(ui, "focus")? {
        Json::Null => None,
        other => match other.as_i64() {
            Some(n) if n >= 0 => Some(n),
            _ => return Err("focus is not null or a natural number".to_string()),
        },
    };
    Ok(State { model: model, ui: Ui { view: view, focus: focus } })
}

pub fn state_to_json(s: &State) -> Json {
    let view = match s.ui.view {
        View::Home => "home",
        View::Graph => "graph",
    };
    let focus = match s.ui.focus {
        None => Json::Null,
        Some(n) => Json::Int(n),
    };
    Json::obj(vec![
        ("model", model_to_json(&s.model)),
        ("ui", Json::obj(vec![("focus", focus), ("view", Json::str(view))])),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    match text(j, "kind")? {
        "showHome" => Ok(Action::ShowHome),
        "showGraph" => Ok(Action::ShowGraph { iid: nat(j, "iid")? }),
        "load" => Ok(Action::Load { model: model_from_json(field(j, "model")?)? }),
        other => Err(format!("unknown action {}", other)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    match a {
        Action::ShowHome => Json::obj(vec![("kind", Json::str("showHome"))]),
        Action::ShowGraph { iid } => {
            Json::obj(vec![("iid", Json::Int(*iid)), ("kind", Json::str("showGraph"))])
        }
        Action::Load { model } => {
            Json::obj(vec![("kind", Json::str("load")), ("model", model_to_json(model))])
        }
    }
}

fn card_to(c: &Card) -> Json {
    let att = match c.attention {
        Attention::Calm => "calm",
        Attention::NeedsYou => "needsYou",
    };
    Json::obj(vec![
        ("attention", Json::str(att)),
        ("blocked", Json::Int(c.blocked)),
        ("done", Json::Int(c.done)),
        ("iid", Json::Int(c.iid)),
        ("workers", Json::Int(c.workers)),
    ])
}

fn card_from(j: &Json) -> Result<Card, String> {
    let att = match text(j, "attention")? {
        "calm" => Attention::Calm,
        "needsYou" => Attention::NeedsYou,
        other => return Err(format!("unknown attention {}", other)),
    };
    Ok(Card {
        iid: nat(j, "iid")?,
        workers: nat(j, "workers")?,
        blocked: nat(j, "blocked")?,
        done: nat(j, "done")?,
        attention: att,
    })
}

fn edge_to(e: &Edge) -> Json {
    match e {
        Edge::InitCaretaker { iid, cid } => Json::obj(vec![
            ("cid", Json::Int(*cid)),
            ("iid", Json::Int(*iid)),
            ("kind", Json::str("initCaretaker")),
        ]),
        Edge::CaretakerWorker { cid, wid, stage } => Json::obj(vec![
            ("cid", Json::Int(*cid)),
            ("kind", Json::str("caretakerWorker")),
            ("stage", Json::str(stage_to(*stage))),
            ("wid", Json::Int(*wid)),
        ]),
        Edge::WorkerRepo { wid, repo } => Json::obj(vec![
            ("kind", Json::str("workerRepo")),
            ("repo", Json::str(repo_to(*repo))),
            ("wid", Json::Int(*wid)),
        ]),
    }
}

fn edge_from(j: &Json) -> Result<Edge, String> {
    match text(j, "kind")? {
        "initCaretaker" => Ok(Edge::InitCaretaker { iid: nat(j, "iid")?, cid: nat(j, "cid")? }),
        "caretakerWorker" => Ok(Edge::CaretakerWorker {
            cid: nat(j, "cid")?,
            wid: nat(j, "wid")?,
            stage: stage_from(text(j, "stage")?)?,
        }),
        "workerRepo" => Ok(Edge::WorkerRepo { wid: nat(j, "wid")?, repo: repo_from(text(j, "repo")?)? }),
        other => Err(format!("unknown edge {}", other)),
    }
}

pub fn effect_to_json(e: &Effect) -> Json {
    match e {
        Effect::HomeView { cards } => Json::obj(vec![
            ("cards", Json::arr(cards.iter().map(card_to).collect())),
            ("kind", Json::str("homeView")),
        ]),
        Effect::GraphView { edges } => Json::obj(vec![
            ("edges", Json::arr(edges.iter().map(edge_to).collect())),
            ("kind", Json::str("graphView")),
        ]),
        Effect::NotFound { iid } => {
            Json::obj(vec![("iid", Json::Int(*iid)), ("kind", Json::str("notFound"))])
        }
    }
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    match text(j, "kind")? {
        "homeView" => {
            let mut cards = Vec::new();
            for c in list(j, "cards")?.iter() {
                cards.push(card_from(c)?);
            }
            Ok(Effect::HomeView { cards: cards })
        }
        "graphView" => {
            let mut edges = Vec::new();
            for e in list(j, "edges")?.iter() {
                edges.push(edge_from(e)?);
            }
            Ok(Effect::GraphView { edges: edges })
        }
        "notFound" => Ok(Effect::NotFound { iid: nat(j, "iid")? }),
        other => Err(format!("unknown effect {}", other)),
    }
}

pub struct CanonicalViewModelMachine;

impl Machine for CanonicalViewModelMachine {
    fn module(&self) -> &'static str {
        "CanonicalViewModel"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let s = state_from_json(initial)?;
        let a = action_from_json(action)?;
        let (s2, effects) = step(&s, &a);
        let out: Vec<Json> = effects.iter().map(effect_to_json).collect();
        Ok((state_to_json(&s2), out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wk(wid: i64, stage: Stage, repo: Repo) -> Worker {
        Worker { wid: wid, stage: stage, repo: repo }
    }

    fn sample() -> Model {
        Model {
            initiatives: vec![
                Initiative {
                    iid: 1,
                    cid: 101,
                    workers: vec![wk(1, Stage::Running, Repo::WebApp), wk(2, Stage::Done, Repo::ApiCore)],
                },
                Initiative { iid: 2, cid: 102, workers: vec![wk(3, Stage::Blocked, Repo::DataPipe)] },
                Initiative { iid: 3, cid: 103, workers: vec![] },
            ],
        }
    }

    fn state(view: View, focus: Option<i64>) -> State {
        State { model: sample(), ui: Ui { view: view, focus: focus } }
    }

    // home_card_has_exact_five_fields: calm exactly when nothing is blocked.
    #[test]
    fn home_card_attention_is_calm_exactly_when_nothing_blocked() {
        for c in home(&sample()).iter() {
            assert_eq!(c.attention == Attention::Calm, c.blocked == 0);
        }
        let cards = home(&sample());
        assert_eq!(cards.len(), 3);
        assert_eq!(cards[1].attention, Attention::NeedsYou);
        assert_eq!(cards[2].workers, 0);
    }

    // graph_three_hop_topology_complete
    #[test]
    fn graph_has_all_three_hops() {
        let m = sample();
        let x = &m.initiatives[0];
        let edges = graph_edges(x);
        assert!(edges.contains(&Edge::InitCaretaker { iid: 1, cid: 101 }));
        for w in x.workers.iter() {
            assert!(edges.contains(&Edge::CaretakerWorker { cid: 101, wid: w.wid, stage: w.stage }));
            assert!(edges.contains(&Edge::WorkerRepo { wid: w.wid, repo: w.repo }));
        }
        assert_eq!(edges.len(), 1 + 2 * x.workers.len());
    }

    // ui_is_pure_projection
    #[test]
    fn ui_actions_never_change_the_model_and_home_is_the_projection() {
        let s = state(View::Graph, Some(2));
        let actions = vec![Action::ShowHome, Action::ShowGraph { iid: 1 }, Action::ShowGraph { iid: 99 }];
        for a in actions.iter() {
            let (s2, _) = step(&s, a);
            assert_eq!(s2.model, s.model);
        }
        let (_, eff) = step(&s, &Action::ShowHome);
        assert_eq!(eff, vec![Effect::HomeView { cards: home(&s.model) }]);
    }

    #[test]
    fn refusal_is_a_value_and_leaves_state_unchanged() {
        let s = state(View::Graph, Some(1));
        let (s2, eff) = step(&s, &Action::ShowGraph { iid: 9 });
        assert_eq!(s2, s);
        assert_eq!(eff, vec![Effect::NotFound { iid: 9 }]);
    }

    #[test]
    fn load_replaces_the_model_and_returns_home() {
        let s = state(View::Graph, Some(1));
        let (s2, _) = step(&s, &Action::Load { model: Model { initiatives: vec![] } });
        assert_eq!(s2.ui, Ui { view: View::Home, focus: None });
        assert!(s2.model.initiatives.is_empty());
    }

    #[test]
    fn json_round_trip_and_malformed_input_fails_closed() {
        let s = state(View::Graph, Some(2));
        let j = state_to_json(&s);
        assert_eq!(state_from_json(&j), Ok(s));
        let bad = Json::obj(vec![("kind", Json::str("explode"))]);
        assert!(action_from_json(&bad).is_err());
        let bad2 = Json::obj(vec![("kind", Json::str("showGraph"))]);
        assert!(action_from_json(&bad2).is_err());
        assert!(state_from_json(&Json::Null).is_err());
        assert!(repo_from("acme/unknown").is_err());
        assert!(stage_from("paused").is_err());
    }

    #[test]
    fn double_submit_is_idempotent() {
        let s = state(View::Home, None);
        let a = Action::ShowGraph { iid: 1 };
        let (s1, e1) = step(&s, &a);
        let (s2, e2) = step(&s1, &a);
        assert_eq!(s1, s2);
        assert_eq!(e1, e2);
    }
}
