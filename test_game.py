"""Play Trail Buddies with two simulated controllers and a test-driven clock."""
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

PAGE = (Path(__file__).parent / "index.html").as_uri()
FAKE = """
window.pads = [0, 1].map(index => ({ index, connected: true, axes: [0, 0, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false })) }));
navigator.getGamepads = () => pads;
window.requestAnimationFrame = () => 0;
window.fetched = [];
window.fetch = async url => { fetched.push(url); return { ok: true, blob: async () => new Blob([]) }; };
window.ms = 1;
window.wait = s => { for (let i = 0; i < s * 60; i++) tick(ms += 1000 / 60); };
window.set = (p, b, on) => { pads[p].buttons[b].pressed = on; };
window.press = (p, b) => { set(p, b, true); wait(.02); set(p, b, false); wait(.02); };
window.start = () => { press(0, 4); press(1, 5); press(0, 0); press(1, 0); go(); wait(3.1); };
window.go = () => { wait(.5); press(0, 0); };  // accept the map
// Skip drawing on long stretches; the rules are the same.
window.fast = f => { const d = draw; draw = () => {}; f(); draw = d; };
window.results = p => COURSE.map(o => players[p].done.get(o));
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", args=["--mute-audio"])
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1920, "height": 1080})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.add_init_script(FAKE)
    pg.goto(PAGE)
    yield pg
    assert errors == []
    pg.close()


def test_starts_only_when_both_are_ready(page):
    page.evaluate("press(0, 4); press(1, 5); press(0, 0); wait(1)")
    assert page.evaluate("[phase, players[0].mode, players[1].mode]") == ["lobby", "ready", "pick"]
    page.evaluate("press(1, 15); press(1, 0)")
    assert page.evaluate("[phase, players[1].buddy]") == ["map", 2]
    page.evaluate("go()")
    assert page.evaluate("phase") == "run"


def test_doing_nothing_still_reaches_the_party(page):
    page.evaluate("start(); fast(() => wait(FINISH / SPEED + .5))")
    assert page.evaluate("[phase, players.every(p => p.mode === 'run')]") == ["party", True]


@pytest.mark.parametrize("chosen", range(5))
def test_pressing_at_any_time_during_the_notice_works(page, chosen):
    """Early and late presses both clear every obstacle; speed never changes."""
    page.evaluate(f"map = {chosen}")
    page.evaluate("""start(); fast(() => { while (phase === "run") { wait(.016);
      [1.6, .12].forEach((when, p) => { const o = ahead(players[p]); if (!o) return; const t = secondsTo(o);
        if (o.kind === "drift") { pads[p].axes[0] = Math.abs(players[p].x - o.lane) < .8 && t < 1.6 ? (o.lane > 0 ? -1 : 1) : 0; return; }
        pads[p].axes[0] = 0; if (t < when && !players[p].air && !players[p].duck) press(p, { log: 0, branch: 1, bell: 2 }[o.kind]); }); } })""")
    assert page.evaluate("[0, 1].map(p => results(p).filter(r => r !== 'great').length)") == [0, 0]


def test_helper_does_everything(page):
    page.evaluate("press(0, 4); press(0, 3); press(0, 0); go(); fast(() => wait(FINISH / SPEED + 3.5))")
    assert page.evaluate("phase") == "party"
    assert page.evaluate("results(0).every(r => r === 'great')")


def test_second_player_can_drop_in_and_leave(page):
    page.evaluate("press(0, 4); press(0, 0); go(); wait(8); press(1, 5); press(1, 0); wait(1)")
    assert page.evaluate("[phase, players[1].mode, players[1].wobble]") == ["run", "run", 0]
    page.evaluate("pads[1].connected = false; wait(1)")
    assert page.evaluate("[phase, players[1].mode]") == ["run", "wait"]


def test_party_then_again(page):
    page.evaluate("start(); fast(() => wait(FINISH / SPEED + .2)); press(0, 0)")
    assert page.evaluate("phase") == "party"
    page.evaluate("wait(2); press(0, 0)")
    assert page.evaluate("[phase, players[0].mode, players[1].mode]") == ["lobby", "ready", "pick"]
    page.evaluate("press(1, 0); go()")
    assert page.evaluate("[phase, z, players[0].stars]") == ["run", 0, 0]


def test_either_player_chooses_the_map_for_both(page):
    page.evaluate("press(0, 4); press(1, 5); press(0, 0); press(1, 0); press(1, 0)")
    assert page.evaluate("[phase, map]") == ["map", 0]  # a double press does not skip the choice
    page.evaluate("press(1, 15)")
    assert page.evaluate("MAPS[map].name") == "Storybook Street"
    page.evaluate("press(0, 1)")
    assert page.evaluate("[phase, players[0].mode, players[1].mode]") == ["lobby", "pick", "ready"]
    page.evaluate("press(0, 0); wait(.5); press(1, 0)")
    assert page.evaluate("[phase, map, COURSE[1].kind, players.every(p => p.mode === 'run')]") == ["run", 1, "log", True]


@pytest.mark.parametrize("chosen", range(5))
def test_every_map_draws_from_start_to_party(page, chosen):
    page.evaluate(f"map = {chosen}")
    page.evaluate("start(); while (phase === 'run') { fast(() => wait(1)); wait(.02); } wait(2)")
    assert page.evaluate("phase") == "party"


def test_music_starts_on_join_and_menu_steps_it(page):
    assert page.evaluate("fetched.length") == 0
    page.evaluate("press(0, 4)")
    assert "coloring-game/music/calm-" in page.evaluate("fetched[0]")
    page.evaluate("press(0, 9)")
    assert page.evaluate("[Music.choice, localStorage.getItem('trail-buddies-music')]") == ["Christmas", "Christmas"]
    page.evaluate("press(0, 9); press(0, 9)")
    assert page.evaluate("Music.choice") == "Off"
    page.reload()
    assert page.evaluate("Music.choice") == "Off"


def test_every_map_has_the_same_obstacles_in_another_order(page):
    orders = page.evaluate("MAPS.map(m => m.order)")
    assert len(orders) == 5 and len({tuple(o) for o in orders}) == 5
    assert all(sorted(o) == sorted(orders[0]) for o in orders)


@pytest.mark.parametrize("chosen", range(8))
def test_every_buddy_draws_in_every_pose(page, chosen):
    page.evaluate(f"players.forEach(p => p.buddy = {chosen}); wait(.1); start(); press(0, 0); wait(.2); press(1, 1); wait(.2); phase = 'party'; wait(.2)")
    assert page.evaluate("players.map(p => p.buddy)") == [chosen, chosen]
