/* 미지아 램프 팝업. 통신은 lampd.py 가 하고 여기서는 유닉스 소켓으로 명령만 보낸다. */
const { Clutter, Gio, GLib, GObject, Meta, Shell, St } = imports.gi;
const Cairo = imports.cairo;
const ByteArray = imports.byteArray;
const ExtensionUtils = imports.misc.extensionUtils;
const Main = imports.ui.main;
const PanelMenu = imports.ui.panelMenu;
const { Switch } = imports.ui.popupMenu;
const { Slider } = imports.ui.slider;
const Me = ExtensionUtils.getCurrentExtension();

// ===== TUNE =====
const TARGETS = [['all', '전체'], ['left', '왼쪽'], ['center', '가운데 위'], ['bottom', '가운데 아래'], ['right', '오른쪽']];
const HALF = { center: '위', bottom: '아래' };      // 가운데 칸을 나눠 쓰는 둘: 모니터 위 조명, 모니터 하단 라이트
const CT = { all: [2600, 6500], left: [2600, 5100], center: [2700, 6500], right: [2600, 5100], bottom: [2700, 6500] };
const DEFAULT_PRESETS = [   // 처음 한 번만 쓰인다. 그 뒤로는 ~/.config/mijia-lamps/presets.json
    { name: 'TV', icon: 'video-display-symbolic', all: { bright: 30, ct: 3000 } },
    { name: '손님', icon: 'sofa', all: { bright: 100, ct: 3705 } },
    { name: '밤', icon: 'weather-clear-night-symbolic', all: { bright: 10, ct: 2700 } },
    { name: '컴퓨터', icon: 'computer-symbolic', all: { bright: 60, ct: 4500 } },
];
const PER_ROW = 4, MAX_PRESETS = 12;
const TIMERS = [15, 30, 60, 90];                     // 끄기 타이머 (분)
const DAYS = ['월', '화', '수', '목', '금', '토', '일'];
const KEY_STEP = 3;       // 밝기 키 신호 한 번에 바뀌는 %. 로프리 Fn+터치바는 한 번 쓸면 신호가 15~20번 온다. 키는 schemas/*.xml
const SEND_MS = 100;      // 끄는 동안 명령 간격
const HOLD_MS = 1500;     // 방금 바꾼 값을 램프 응답이 덮지 않게 하는 시간
// ================

const PRESET_FILE = GLib.build_filenamev([GLib.get_user_config_dir(), 'mijia-lamps', 'presets.json']);
function loadPresets() {
    if (!GLib.file_test(PRESET_FILE, GLib.FileTest.EXISTS)) return [...DEFAULT_PRESETS];
    try { return JSON.parse(ByteArray.toString(GLib.file_get_contents(PRESET_FILE)[1])); } catch (e) {
        logError(e, 'mijia-lamps: presets.json'); GLib.rename(PRESET_FILE, `${PRESET_FILE}.broken`); return [...DEFAULT_PRESETS];
    }
}
function savePresets(list) {
    GLib.mkdir_with_parents(GLib.path_get_dirname(PRESET_FILE), 0o700);
    GLib.file_set_contents(PRESET_FILE, JSON.stringify(list, null, 1));
}
const clampCt = (id, ct) => Math.min(CT[id][1], Math.max(CT[id][0], ct));

const icon = name => name.includes('-')
    ? new St.Icon({ icon_name: name, icon_size: 22 })
    : new St.Icon({ gicon: Gio.icon_new_for_string(`${Me.path}/icons/${name}-symbolic.svg`), icon_size: 22 });

function pill(cr, w, h) {
    cr.newSubPath();
    cr.arc(w - h / 2, h / 2, h / 2, -Math.PI / 2, Math.PI / 2);
    cr.arc(h / 2, h / 2, h / 2, Math.PI / 2, Math.PI * 1.5);
    cr.closePath();
}
function bulb(cr, x, y, r, rays) {
    cr.setSourceRGBA(1, 1, 1, 0.95);
    cr.arc(x, y - r * 0.3, r, 0, 2 * Math.PI); cr.fill();
    cr.rectangle(x - r * 0.5, y + r * 0.8, r, r * 0.45); cr.fill();
    if (!rays) return;
    cr.setLineWidth(1.5);
    for (let i = 0; i < 5; i++) {
        const a = Math.PI + i * Math.PI / 4;
        cr.moveTo(x + Math.cos(a) * r * 1.5, y - r * 0.3 + Math.sin(a) * r * 1.5);
        cr.lineTo(x + Math.cos(a) * r * 2, y - r * 0.3 + Math.sin(a) * r * 2); cr.stroke();
    }
}

const LampSlider = GObject.registerClass(class MijiaLampSlider extends Slider {
    _init(kind) { super._init(0); this._kind = kind; this.style_class = 'mijia-slider'; }
    vfunc_repaint() {
        const cr = this.get_context(), [w, h] = this.get_surface_size(), x = h / 2 + (w - h) * this._value;
        pill(cr, w, h); cr.clip();
        if (this._kind === 'bright') {
            cr.setSourceRGB(0.23, 0.23, 0.23); cr.paint();
            cr.setSourceRGB(0.965, 0.75, 0.333); pill(cr, x + h / 2, h); cr.fill();
            bulb(cr, h * 0.5, h / 2, h * 0.13, false); bulb(cr, w - h * 0.5, h / 2, h * 0.13, true);
        } else {
            const g = new Cairo.LinearGradient(0, 0, w, 0);
            [[0, .80, .47, .17], [.35, .86, .62, .24], [.67, .90, .89, .71], [.85, .77, .82, .89], [1, .77, .82, .89]]
                .forEach(([p, r, gg, b]) => g.addColorStopRGBA(p, r, gg, b, 1));
            cr.setSource(g); cr.paint();
            cr.setSourceRGB(1, 1, 1); cr.arc(x, h / 2, h / 2 - 4, 0, 2 * Math.PI); cr.fill();
        }
        cr.$dispose();
    }
});

const Indicator = GObject.registerClass(class MijiaIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.5, '미지아 램프');
        this._lamps = {}; this._target = 'all'; this._hold = {}; this._timers = {}; this._want = {};
        this._cancel = new Gio.Cancellable();
        this._panelIcon = icon('lamp'); this._panelIcon.style_class = 'system-status-icon';
        this.add_child(this._panelIcon);
        this._build();
        this.menu.connect('open-state-changed', (_m, open) => {
            this._send({ watch: open }); if (open) this._refresh();
            if (!open) { this._page(false); this._naming(false); if (this._editing) { this._editing = false; this._drawPresets(); } }
        });
        this._connect(); this._refresh();
    }

    _build() {
        const box = this.menu.box; box.add_style_class_name('mijia-box');
        const V = (cls, p = {}) => new St.BoxLayout({ vertical: true, style_class: cls, x_expand: true, ...p });
        const R = (cls, p = {}) => new St.BoxLayout({ style_class: cls, x_expand: true, ...p });
        const top = new St.Widget({ layout_manager: new Clutter.BinLayout(), x_expand: true }); box.add_child(top);
        this._title = new St.Label({ text: '조명', style_class: 'mijia-title', x_expand: true, x_align: Clutter.ActorAlign.CENTER }); top.add_child(this._title);
        this._pageBtn = new St.Button({ style_class: 'mijia-page', can_focus: true, x_expand: true, x_align: Clutter.ActorAlign.END,
            child: new St.Icon({ icon_name: 'alarm-symbolic', icon_size: 18 }), accessible_name: '예약' });
        this._pageBtn.connect('clicked', () => this._page(!this._auto.visible)); top.add_child(this._pageBtn);
        this._sub = new St.Label({ style_class: 'mijia-sub', x_expand: true }); box.add_child(this._sub);
        const cards = this._main = V('mijia-cards'); box.add_child(cards);

        const row = R('mijia-row'); row.layout_manager.homogeneous = true; cards.add_child(row);
        this._tiles = {}; const middle = V('mijia-halves');
        for (const [id, name] of TARGETS) {
            const half = HALF[id], tile = half ? R('mijia-tile half', { y_expand: true }) : V('mijia-tile');
            const power = new St.Button({ style_class: half ? 'mijia-power half' : 'mijia-power', can_focus: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER,
                child: new St.Icon({ icon_name: 'system-shutdown-symbolic', icon_size: half ? 16 : 22 }), accessible_name: `${name} 전원` });
            power.connect('clicked', () => this._command(id, { on: !this._view(id).on }));
            const label = new St.Button({ label: half ?? name, style_class: half ? 'mijia-name half' : 'mijia-name', can_focus: true, x_expand: true, accessible_name: `${name} 선택` });
            label.connect('clicked', () => { this._target = id; this._hold = {}; this._refresh(); });
            tile.add_child(power); tile.add_child(label);
            if (half) { middle.add_child(tile); if (!middle.get_parent()) row.add_child(middle); } else row.add_child(tile);
            this._tiles[id] = { tile, power };
        }

        this._sliders = {};
        for (const [key, title] of [['bright', '밝기'], ['ct', '색온도']]) {
            const card = V('mijia-card'), head = R('mijia-row');
            const value = new St.Label({ style_class: 'mijia-value', y_align: Clutter.ActorAlign.CENTER }), slider = new LampSlider(key);
            head.add_child(new St.Label({ text: title, style_class: 'mijia-label', y_align: Clutter.ActorAlign.CENTER })); head.add_child(value);
            card.add_child(head); card.add_child(slider); cards.add_child(card);
            slider.connect('notify::value', () => { if (!this._syncing) this._slide(key); });
            slider.connect('drag-end', () => this._flush(key));
            this._sliders[key] = { card, slider, value };
        }

        const card = V('mijia-card'), head = R('mijia-row'); cards.add_child(card);
        head.add_child(new St.Label({ text: '프리셋', style_class: 'mijia-label', x_expand: true, y_align: Clutter.ActorAlign.CENTER }));
        this._saveBtn = new St.Button({ label: '+ 저장', style_class: 'mijia-link', can_focus: true });
        this._editBtn = new St.Button({ label: '삭제', style_class: 'mijia-link', can_focus: true });
        this._saveBtn.connect('clicked', () => this._naming(!this._nameRow.visible));
        this._editBtn.connect('clicked', () => { this._editing = !this._editing; this._naming(false); this._drawPresets(); });
        head.add_child(this._saveBtn); head.add_child(this._editBtn); card.add_child(head);

        this._nameRow = R('mijia-row', { visible: false });
        this._entry = new St.Entry({ style_class: 'mijia-entry', hint_text: '이름', can_focus: true, x_expand: true });
        this._entry.clutter_text.connect('activate', () => this._savePreset());
        const ok = new St.Button({ label: '저장', style_class: 'mijia-ok', can_focus: true });
        ok.connect('clicked', () => this._savePreset());
        this._nameRow.add_child(this._entry); this._nameRow.add_child(ok); card.add_child(this._nameRow);
        this._grid = V('mijia-grid'); card.add_child(this._grid);
        this._list = loadPresets(); this._drawPresets();

        if (!GLib.file_test(PRESET_FILE, GLib.FileTest.EXISTS)) savePresets(this._list);      // 예약이 이 파일을 읽는다

        this._auto = V('mijia-cards', { visible: false }); box.add_child(this._auto);
        this._buildAuto(V, R);
    }

    // ---- 예약 화면
    _buildAuto(V, R) {
        const label = (text, p = {}) => new St.Label({ text, style_class: 'mijia-label', y_align: Clutter.ActorAlign.CENTER, ...p });
        const chip = (text, cb) => { const b = new St.Button({ label: text, style_class: 'mijia-chip', can_focus: true, x_expand: true }); b.connect('clicked', cb); return b; };
        this._chip = chip;

        const timer = V('mijia-card'), th = R('mijia-row'); this._timerText = new St.Label({ style_class: 'mijia-value', y_align: Clutter.ActorAlign.CENTER });
        th.add_child(label('끄기 타이머')); th.add_child(this._timerText); timer.add_child(th);
        const tr = R('mijia-row'); tr.layout_manager.homogeneous = true; timer.add_child(tr);
        for (const m of TIMERS) tr.add_child(chip(`${m}분`, () => this._send({ timer: m })));
        this._timerCancel = chip('취소', () => this._send({ timer: 0 })); tr.add_child(this._timerCancel); this._auto.add_child(timer);

        const toggle = (key, text) => {
            const sw = new Switch(false), b = new St.Button({ style_class: 'mijia-card mijia-toggle', can_focus: true, x_expand: true, child: R('mijia-row') });
            const col = V(''), note = new St.Label({ style_class: 'mijia-note', visible: false }); col.add_child(label(text)); col.add_child(note);
            b.child.add_child(col); sw.y_align = Clutter.ActorAlign.CENTER; b.child.add_child(sw); this._auto.add_child(b);
            b.connect('clicked', () => this._send({ settings: { [key]: !sw.state } })); return { sw, note };
        };
        this._warm = toggle('warm', '저녁엔 서서히 따뜻하게'); this._warm.note.visible = true;
        this._lock = toggle('lock_off', '화면을 잠그면 끄기');

        const card = V('mijia-card'), head = R('mijia-row'); head.add_child(label('예약', { x_expand: true }));
        this._addBtn = new St.Button({ label: '+ 추가', style_class: 'mijia-link', can_focus: true });
        this._addBtn.connect('clicked', () => this._scheduleForm(!this._form.visible)); head.add_child(this._addBtn); card.add_child(head);
        this._form = V('mijia-form', { visible: false }); card.add_child(this._form);
        this._schedules = V('mijia-grid');
        const scroll = new St.ScrollView({ style_class: 'mijia-scroll', hscrollbar_policy: St.PolicyType.NEVER, vscrollbar_policy: St.PolicyType.AUTOMATIC, overlay_scrollbars: true });
        scroll.add_actor(this._schedules); card.add_child(scroll); this._auto.add_child(card);
    }
    _page(auto) {
        this._auto.visible = auto; this._main.visible = !auto; this._title.text = auto ? '예약과 타이머' : '조명';
        this._pageBtn.child.icon_name = auto ? 'go-previous-symbolic' : 'alarm-symbolic'; this._pageBtn.accessible_name = auto ? '뒤로' : '예약';
        this._naming(false); this._scheduleForm(false); this._refresh();
    }
    _scheduleForm(show) {
        this._form.visible = show; this._addBtn.label = show ? '취소' : '+ 추가'; this._form.destroy_all_children(); if (!show) return;
        const R = () => { const r = new St.BoxLayout({ style_class: 'mijia-row', x_expand: true }); r.layout_manager.homogeneous = true; return r; };
        const days = new Set([0, 1, 2, 3, 4]); let action = 'off';
        const time = new St.Entry({ style_class: 'mijia-entry', text: '09:00', can_focus: true, x_expand: true }), error = new St.Label({ style_class: 'mijia-error', visible: false });
        const dayRow = R(), sync = [];
        DAYS.forEach((d, i) => {
            const b = this._chip(d, () => { days.has(i) ? days.delete(i) : days.add(i); sync.forEach(f => f()); });
            sync.push(() => days.has(i) ? b.add_style_class_name('on') : b.remove_style_class_name('on')); dayRow.add_child(b);
        });
        const hint = new St.Label({ style_class: 'mijia-note' }); sync.push(() => { hint.text = days.size ? `${this._dayText([...days])}마다 실행` : '요일을 안 고르면 한 번만 실행'; });
        const acts = [['off', '끄기'], ['on', '켜기'], ...this._list.map(p => [`preset:${p.name}`, p.name])], grid = new St.BoxLayout({ vertical: true, style_class: 'mijia-chips' });
        let line;
        acts.forEach(([a, name], i) => {
            if (i % PER_ROW === 0) { line = R(); grid.add_child(line); }
            const b = this._chip(name, () => { action = a; sync.forEach(f => f()); }); sync.push(() => a === action ? b.add_style_class_name('on') : b.remove_style_class_name('on')); line.add_child(b);
        });
        while (line.get_n_children() < PER_ROW) line.add_child(new St.Widget({ x_expand: true }));
        const save = () => {
            const m = time.text.trim().match(/^([01]?\d|2[0-3]):?([0-5]\d)$/);
            if (!m) { error.text = '시각을 09:00 처럼 적어 주세요'; error.visible = true; return; }
            this._send({ schedule_add: { time: `${m[1].padStart(2, '0')}:${m[2]}`, days: [...days], action } }); this._scheduleForm(false);
        };
        const ok = new St.Button({ label: '예약 저장', style_class: 'mijia-ok mijia-save', can_focus: true, x_expand: true }); ok.connect('clicked', save); time.clutter_text.connect('activate', save);
        for (const a of [time, error, dayRow, hint, grid, ok]) this._form.add_child(a);
        sync.forEach(f => f()); time.grab_key_focus(); time.clutter_text.set_selection(0, -1);
    }
    _dayText(d) {
        const k = [...d].sort().join(''); return { '': '한 번', '0123456': '매일', '01234': '평일', '56': '주말' }[k] ?? [...k].map(i => DAYS[i]).join('·');
    }
    _refreshAuto() {
        const m = this._info; if (!m || !this._auto.visible) return;
        this._lock.sw.state = m.settings.lock_off; this._warm.sw.state = m.settings.warm;
        this._warm.note.text = !m.settings.warm ? '해 질 때부터 밤 10시 반까지 2700 K로' : m.warm_paused ? '직접 조절해서 오늘은 멈춤' : `오늘 ${m.sunset}부터 밤 10시 반까지 2700 K로`;
        const left = m.timer ? Math.ceil((m.timer - Date.now() / 1000) / 60) : 0;
        this._timerText.text = m.timer ? `|  ${Math.max(1, left)}분 뒤 꺼짐` : ''; this._timerCancel.reactive = !!m.timer; this._timerCancel.opacity = m.timer ? 255 : 90;
        const key = JSON.stringify(m.settings.schedules); if (key === this._schedKey) return; this._schedKey = key;
        this._schedules.destroy_all_children();
        if (!m.settings.schedules.length) this._schedules.add_child(new St.Label({ text: '아직 예약이 없습니다', style_class: 'mijia-note' }));
        for (const s of m.settings.schedules) {
            const row = new St.BoxLayout({ style_class: 'mijia-row', x_expand: true }), what = { on: '켜기', off: '끄기' }[s.action] ?? s.action.slice(7);
            const text = new St.BoxLayout({ vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER, opacity: s.on ? 255 : 120 });
            text.add_child(new St.Label({ text: s.time, style_class: 'mijia-time' })); text.add_child(new St.Label({ text: `${this._dayText(s.days)}  ·  ${what}`, style_class: 'mijia-note' }));
            const sw = new St.Button({ child: new Switch(s.on), can_focus: true, y_align: Clutter.ActorAlign.CENTER, accessible_name: `${s.time} 예약` }); sw.connect('clicked', () => this._send({ schedule_on: [s.id, !s.on] }));
            const del = new St.Button({ child: new St.Icon({ icon_name: 'user-trash-symbolic', icon_size: 16 }), style_class: 'mijia-link', can_focus: true, y_align: Clutter.ActorAlign.CENTER, accessible_name: '예약 삭제' });
            del.connect('clicked', () => this._send({ schedule_del: s.id })); row.add_child(text); row.add_child(sw); row.add_child(del); this._schedules.add_child(row);
        }
    }

    _drawPresets() {
        this._grid.destroy_all_children(); this._presets = [];
        this._editBtn.label = this._editing ? '완료' : '삭제';
        let line;
        this._list.forEach((p, i) => {
            if (i % PER_ROW === 0) {
                line = new St.BoxLayout({ style_class: 'mijia-row', x_expand: true }); line.layout_manager.homogeneous = true; this._grid.add_child(line);
            }
            const col = new St.BoxLayout({ vertical: true, x_expand: true });
            const b = new St.Button({ style_class: 'mijia-preset', child: icon(this._editing ? 'user-trash-symbolic' : p.icon ?? 'lamp'), can_focus: true, x_align: Clutter.ActorAlign.CENTER, accessible_name: p.name });
            if (this._editing) b.add_style_class_name('delete');
            b.connect('clicked', () => this._editing ? this._deletePreset(i) : this._applyPreset(p));
            col.add_child(b); col.add_child(new St.Label({ text: p.name, style_class: 'mijia-preset-name', x_expand: true })); line.add_child(col);
            this._presets.push({ b, p });
        });
        while (line && line.get_n_children() < PER_ROW) line.add_child(new St.Widget({ x_expand: true }));   // 마지막 줄 칸 맞춤
        this._refresh();
    }
    _ids(target) { return target === 'all' ? Object.keys(this._lamps) : [target]; }
    // 프리셋에서 램프 하나의 목표값. all = 모두 같은 값, lamps = 램프별로 저장한 값
    _goal(p, id) { return p.lamps ? p.lamps[id] : { on: true, bright: p.all.bright, ct: clampCt(id, p.all.ct) }; }
    _applyPreset(p) {
        this._hold = {};
        for (const id of this._ids(this._target)) { const g = this._goal(p, id); if (g) this._command(id, g.on ? g : { on: false }); }
    }
    _naming(show) {
        const full = this._list.length >= MAX_PRESETS, up = Object.values(this._lamps).some(l => l.online);
        this._nameRow.visible = show && up && !full;
        if (show && full) this._sub.text = `프리셋은 ${MAX_PRESETS}개까지 저장됩니다`;
        if (!this._nameRow.visible) return;
        if (this._editing) { this._editing = false; this._drawPresets(); }
        let n = 1; while (this._list.some(p => p.name === `내 설정 ${n}`)) n++;
        this._entry.text = `내 설정 ${n}`; this._entry.grab_key_focus(); this._entry.clutter_text.set_selection(0, -1);
    }
    _savePreset() {
        const name = this._entry.text.trim(); if (!name) return;
        const lamps = {};
        for (const [id, l] of Object.entries(this._lamps)) if (l.online) lamps[id] = { on: l.on, bright: l.bright, ct: l.ct };
        if (!Object.keys(lamps).length) return;
        const i = this._list.findIndex(p => p.name === name), item = { name, icon: this._list[i]?.icon ?? 'lamp', lamps };
        if (i >= 0) this._list[i] = item; else this._list.push(item);      // 같은 이름이면 덮어쓴다
        savePresets(this._list); this._naming(false); this._drawPresets();
    }
    _deletePreset(i) {
        this._list.splice(i, 1); savePresets(this._list);
        if (!this._list.length) this._editing = false;
        this._drawPresets();
    }

    // 대상의 현재 값. 전체는 켜진 램프의 평균 밝기, 색온도는 범위가 가장 넓은 가운데 램프 기준
    _view(id) {
        if (id !== 'all') return this._lamps[id] ?? { online: false, on: false, bright: 0, ct: 0 };
        const up = Object.values(this._lamps).filter(l => l.online), on = up.filter(l => l.on), use = on.length ? on : up;
        if (!up.length) return { online: false, on: false, bright: 0, ct: 0 };
        const c = this._lamps.center;
        return { online: true, on: on.length > 0, bright: Math.round(use.reduce((s, l) => s + l.bright, 0) / use.length),
            ct: use.includes(c) ? c.ct : use[0].ct };
    }

    _fromSlider(key) {
        const v = this._sliders[key].slider.value;
        if (key === 'bright') return Math.max(1, Math.round(1 + v * 99));
        const [lo, hi] = CT[this._target]; return Math.round(lo + v * (hi - lo));
    }
    _slide(key) {
        const v = this._fromSlider(key);
        this._want[key] = { target: this._target, v };
        this._hold[key] = Date.now() + HOLD_MS; this._text(key, v);
        if (this._timers[key]) return;
        this._flush(key);
        this._timers[key] = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SEND_MS, () => {
            if (this._want[key]) { this._flush(key); return GLib.SOURCE_CONTINUE; }
            this._timers[key] = 0; return GLib.SOURCE_REMOVE;
        });
    }
    _flush(key) {
        const w = this._want[key]; if (!w) return;
        this._want[key] = null; this._send({ target: w.target, set: { [key]: w.v } });
    }
    _command(target, set) {
        this._send({ target, set });
        for (const id of target === 'all' ? Object.keys(this._lamps) : [target])   // 누르자마자 화면에 반영, 곧 실제 값으로 맞춰진다
            if (this._lamps[id]?.online) this._lamps[id] = { ...this._lamps[id], ...set, ...(set.ct ? { ct: clampCt(id, set.ct) } : {}) };
        this._refresh();
    }

    // 단축키: 켜진 램프를 각각 같은 만큼 올리고 내려 서로의 밝기 차이를 유지한다
    keyBright(delta) {
        const on = Object.entries(this._lamps).filter(([, l]) => l.online && l.on);
        if (!on.length) { this._osd('조명 꺼짐', 0); return; }
        const now = Date.now(); if (now > (this._keyUntil ?? 0)) this._keyGoal = {};
        this._keyUntil = now + HOLD_MS;      // 연달아 누르면 램프 응답을 기다리지 않고 이어서 더한다
        for (const [id, l] of on) {
            this._keyGoal[id] = Math.max(1, Math.min(100, (this._keyGoal[id] ?? l.bright) + delta));
            this._command(id, { bright: this._keyGoal[id] });
        }
        const goals = on.map(([id]) => this._keyGoal[id]); this._osd(null, goals.reduce((a, b) => a + b) / goals.length / 100);
    }
    keyToggle() {
        const v = this._view('all'); if (!v.online) { this._osd('램프를 찾는 중', 0); return; }
        this._command('all', { on: !v.on }); this._osd(v.on ? '조명 끔' : '조명 켬', v.on ? 0 : v.bright / 100);
    }
    _osd(label, level) { Main.osdWindowManager.show(-1, Gio.icon_new_for_string(`${Me.path}/icons/lamp-symbolic.svg`), label, level); }

    _text(key, v) { this._sliders[key].value.text = key === 'bright' ? `|  ${v}%` : `|  ${v} K`; }
    _refresh() {
        const all = Object.values(this._lamps), up = all.filter(l => l.online), n = up.filter(l => l.on).length;
        this._sub.text = !this._out ? '램프 서비스에 연결 중' : !up.length ? '램프를 찾는 중' : `${up.length < all.length ? `${up.length}/${all.length}대 연결됨` : '연결됨'}  ·  ${n ? `${n}개 켜짐` : '모두 꺼짐'}`;
        this._panelIcon.opacity = n ? 255 : 110;
        if (!this.menu.isOpen) return;       // 닫혀 있으면 아이콘만 갱신
        this._refreshAuto();
        for (const [id] of TARGETS) {
            const v = this._view(id), { tile, power } = this._tiles[id];
            const cls = (a, c, on) => on ? a.add_style_class_name(c) : a.remove_style_class_name(c);
            cls(tile, 'selected', id === this._target); cls(power, 'on', v.online && v.on); cls(power, 'offline', !v.online); power.reactive = v.online;
        }
        const v = this._view(this._target), live = v.online && v.on;
        this._syncing = true;
        for (const key of ['bright', 'ct']) {
            const { card, slider } = this._sliders[key];
            card.opacity = live ? 255 : 110; slider.reactive = live;
            if (slider._dragging || (this._hold[key] ?? 0) > Date.now()) continue;
            const [lo, hi] = key === 'bright' ? [1, 100] : CT[this._target];
            slider.value = (v[key] - lo) / (hi - lo); this._text(key, v[key]);
        }
        this._syncing = false;
        for (const { b, p } of this._presets) {
            const ids = this._ids(this._target).filter(id => this._goal(p, id)), hit = !this._editing && ids.length > 0 && ids.every(id => {
                const l = this._lamps[id], g = this._goal(p, id);
                return l?.online && g && l.on === g.on && (!g.on || (l.bright === g.bright && Math.abs(l.ct - g.ct) < 30));
            });
            if (hit) b.add_style_class_name('active'); else b.remove_style_class_name('active');
        }
    }

    _connect() {
        const path = GLib.getenv('LAMPD_SOCK') || `${GLib.get_user_runtime_dir()}/mijia-lamps.sock`;
        new Gio.SocketClient().connect_async(new Gio.UnixSocketAddress({ path }), this._cancel, (c, res) => {
            try { this._conn = c.connect_finish(res); } catch (e) { this._retry(e); return; }
            this._out = this._conn.get_output_stream();
            this._in = new Gio.DataInputStream({ base_stream: this._conn.get_input_stream() });
            this._send({ watch: this.menu.isOpen }); this._read();
        });
    }
    _read() {
        this._in.read_line_async(0, this._cancel, (s, res) => {
            try {
                const [line] = s.read_line_finish(res);
                if (!line) throw new Error('끊김');
                const m = JSON.parse(ByteArray.toString(line));
                this._lamps = m.lamps; this._info = m; this._refresh(); this._read();
            } catch (e) { this._retry(e); }
        });
    }
    _retry(e) {
        if (this._cancel.is_cancelled() || e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED)) return;
        this._out = null; this._lamps = {}; this._refresh();
        if (this._reconnect) return;
        this._reconnect = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 3, () => { this._reconnect = 0; this._connect(); return GLib.SOURCE_REMOVE; });
    }
    _send(o) { try { this._out?.write_all(`${JSON.stringify(o)}\n`, null); } catch (e) { logError(e, 'mijia-lamps'); } }

    _onDestroy() {
        this._cancel.cancel();
        for (const id of [...Object.values(this._timers), this._reconnect]) if (id) GLib.source_remove(id);
        try { this._conn?.close(null); } catch (e) { }
        super._onDestroy();
    }
});

let indicator = null;
function init() { }
const KEYS = { 'bright-up': () => indicator.keyBright(KEY_STEP), 'bright-down': () => indicator.keyBright(-KEY_STEP), 'toggle-all': () => indicator.keyToggle() };
function enable() {
    indicator = new Indicator(); Main.panel.addToStatusArea('mijia-lamps', indicator);
    const s = ExtensionUtils.getSettings('org.gnome.shell.extensions.mijia-lamps');
    for (const k in KEYS) Main.wm.addKeybinding(k, s, Meta.KeyBindingFlags.NONE, Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, KEYS[k]);
}
function disable() {
    for (const k in KEYS) Main.wm.removeKeybinding(k);
    indicator?.destroy(); indicator = null;
}
