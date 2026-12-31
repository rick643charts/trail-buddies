"""Play Trail Buddies with two simulated controllers and a test-driven clock."""
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

PAGE = (Path(__file__).parent / "index.html").as_uri()
FAKE = """
window.pads = [0, 1].map(index => ({ index, connected: true, axes: [0, 0, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false })) }));
navigator.getGamepads = () => pads;
window.requestAnimationFrame = () => 0;
window.ms = 1;
window.wait = s => { for (let i = 0; i < s * 60; i++) tick(ms += 1000 / 60); };
window.set = (p, b, on) => { pads[p].buttons[b].pressed = on; };
window.press = (p, b) => { set(p, b, true); wait(.02); set(p, b, false); wait(.02); };
window.start = () => { press(0, 4); press(1, 5); press(0, 0); press(1, 0); wait(3.1); };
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
    assert page.evaluate("[phase, players[1].buddy]") == ["run", 2]


def test_doing_nothing_still_reaches_the_party(page):
    page.evaluate("start(); fast(() => wait(FINISH / SPEED + .5))")
    assert page.evaluate("[phase, players.every(p => p.mode === 'run')]") == ["party", True]


def test_pressing_at_any_time_during_the_notice_works(page):
    """Early and late presses both clear every obstacle; speed never changes."""
    page.evaluate("""start(); fast(() => { while (phase === "run") { wait(.016);
      [1.6, .12].forEach((when, p) => { const o = ahead(players[p]); if (!o) return; const t = secondsTo(o);
        if (o.kind === "drift") { pads[p].axes[0] = Math.abs(players[p].x - o.lane) < .8 && t < 1.6 ? (o.lane > 0 ? -1 : 1) : 0; return; }
        pads[p].axes[0] = 0; if (t < when && !players[p].air && !players[p].duck) press(p, { log: 0, branch: 1, bell: 2 }[o.kind]); }); } })""")
    assert page.evaluate("[0, 1].map(p => results(p).filter(r => r !== 'great').length)") == [0, 0]


def test_helper_does_everything(page):
    page.evaluate("press(0, 4); press(0, 3); press(0, 0); fast(() => wait(FINISH / SPEED + 3.5))")
    assert page.evaluate("phase") == "party"
    assert page.evaluate("results(0).every(r => r === 'great')")


def test_second_player_can_drop_in_and_leave(page):
    page.evaluate("press(0, 4); press(0, 0); wait(8); press(1, 5); press(1, 0); wait(1)")
    assert page.evaluate("[phase, players[1].mode, players[1].wobble]") == ["run", "run", 0]
    page.evaluate("pads[1].connected = false; wait(1)")
    assert page.evaluate("[phase, players[1].mode]") == ["run", "wait"]


def test_party_then_again(page):
    page.evaluate("start(); fast(() => wait(FINISH / SPEED + .2)); press(0, 0)")
    assert page.evaluate("phase") == "party"
    page.evaluate("wait(2); press(0, 0)")
    assert page.evaluate("[phase, players[0].mode, players[1].mode]") == ["lobby", "ready", "pick"]
    page.evaluate("press(1, 0)")
    assert page.evaluate("[phase, z, players[0].stars]") == ["run", 0, 0]
