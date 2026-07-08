from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any


def node_id(prefix: str) -> str:
    return (prefix + "_" + uuid.uuid4().hex[:12]).replace("-", "_")


def load_existing_config(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    config: dict[str, Any] = {}
    for node in data:
        if node.get("type") == "mqtt-broker" and "broker" not in config:
            config["broker"] = dict(node)
        if node.get("type") == "ui-base" and "base" not in config:
            config["base"] = dict(node)
        if node.get("type") == "ui-theme" and "theme" not in config:
            config["theme"] = dict(node)
        if node.get("type") == "global-config" and "global" not in config:
            config["global"] = dict(node)
    return config


def ensure_config(config: dict[str, Any]) -> dict[str, Any]:
    broker = config.get("broker") or {
        "id": "ai_home_broker_001",
        "type": "mqtt-broker",
        "name": "AI Home MQTT",
        "broker": "47.106.204.187",
        "port": "1883",
        "clientid": "",
        "autoConnect": True,
        "usetls": False,
        "protocolVersion": "4",
        "keepalive": "60",
        "cleansession": True,
        "birthTopic": "",
        "birthQos": "0",
        "birthPayload": "",
        "birthMsg": {},
        "closeTopic": "",
        "closeQos": "0",
        "closePayload": "",
        "closeMsg": {},
        "willTopic": "",
        "willQos": "0",
        "willPayload": "",
        "willMsg": {},
        "sessionExpiry": "",
    }
    base = config.get("base") or {
        "id": "ui_base_remote_home",
        "type": "ui-base",
        "name": "RK3588远程家庭管家",
        "path": "/dashboard",
        "appIcon": "",
        "includeClientData": True,
        "acceptsClientConfig": ["ui-notification", "ui-control"],
        "showPathInSidebar": False,
        "showPageTitle": True,
        "navigationStyle": "default",
        "titleBarStyle": "default",
    }
    theme = config.get("theme") or {
        "id": "ai_theme_remote_home",
        "type": "ui-theme",
        "name": "远程家庭管家主题",
        "colors": {
            "surface": "#ffffff",
            "primary": "#4D8DFF",
            "bgPage": "#f4f7fb",
            "groupBg": "#ffffff",
            "groupOutline": "#d7dde8",
        },
        "sizes": {"pagePadding": "12px", "groupGap": "12px", "groupBorderRadius": "14px", "widgetGap": "10px"},
    }
    global_config = config.get("global") or {"id": "global_config_remote_home", "type": "global-config", "env": []}
    return {"broker": broker, "base": base, "theme": theme, "global": global_config}


AGGREGATOR_FUNCTION = r"""
let p = msg.payload;
if (Buffer.isBuffer(p)) p = p.toString();
if (typeof p === 'string') {
    try { p = JSON.parse(p.trim()); }
    catch (e) { p = { text: p }; }
}
if (!p || typeof p !== 'object') p = {};

const topic = msg.topic || '';
const state = flow.get('rk_home_state') || {
    devices: {
        livingroom_light: { id:'livingroom_light', name:'客厅灯', on:false, brightness:0, mode:'' },
        curtain: { id:'curtain', name:'窗帘', on:false, brightness:0, mode:'' },
        fan: { id:'fan', name:'风扇', on:false, brightness:0, mode:'' },
        ambient_light: { id:'ambient_light', name:'氛围灯', on:false, brightness:0, mode:'' },
        speaker: { id:'speaker', name:'音响', on:false, brightness:0, mode:'' }
    },
    presence: { person_detected:false, person_count:0, known:false, stranger:false, name:'', emotion:'unknown', confidence:0, room:'' },
    pose: { pose:'unknown', fall_suspected:false, fall_confirmed:false, still_seconds:0, confidence:0 },
    ai: { emotion:'unknown', confidence:0, last_user:'', last_reply:'' },
    lastTopic: '',
    updatedAt: ''
};
const messages = flow.get('rk_chat_messages') || [];

function nowText() {
    return new Date().toLocaleString('zh-CN', { hour12:false });
}
function addMessage(role, text, extra={}) {
    text = String(text || '').trim();
    if (!text) return;
    const id = extra.id || `${Date.now()}_${Math.random().toString(16).slice(2)}`;
    if (messages.some(m => m.id === id)) return;
    messages.push({
        id,
        role,
        name: extra.name || (role === 'user' ? '主人' : '小智'),
        text,
        time: extra.time || nowText(),
        ts: extra.ts || new Date().toISOString(),
        emotion: extra.emotion || '',
        confidence: Number(extra.confidence || 0)
    });
    while (messages.length > 80) messages.shift();
}
function setDevice(id, patch) {
    if (!state.devices[id]) state.devices[id] = { id, name:id, on:false, brightness:0, mode:'' };
    Object.assign(state.devices[id], patch);
}
function boolValue(v) {
    if (typeof v === 'boolean') return v;
    if (typeof v === 'number') return !!v;
    const s = String(v || '').toLowerCase();
    if (['on','open','true','1','开启','打开'].includes(s)) return true;
    if (['off','close','closed','false','0','关闭','关'].includes(s)) return false;
    return undefined;
}
function cmdToOn(cmd) {
    cmd = String(cmd || '').toLowerCase();
    if (['turn_on','on','open'].includes(cmd)) return true;
    if (['turn_off','off','close'].includes(cmd)) return false;
    return undefined;
}

const topicToDevice = {
    'home/livingroom/light/set':'livingroom_light',
    'home/livingroom/light/state':'livingroom_light',
    'home/curtain/set':'curtain',
    'home/curtain/state':'curtain',
    'home/fan/set':'fan',
    'home/fan/state':'fan',
    'home/ambient/light/set':'ambient_light',
    'home/ambient/light/state':'ambient_light',
    'home/speaker/set':'speaker',
    'home/speaker/state':'speaker'
};

if (topic === 'home/remote/chat/message') {
    addMessage(p.role || 'assistant', p.text || p.reply || '', p);
}
if (topic === 'home/assistant/snapshot') {
    if (Array.isArray(p.devices)) {
        for (const d of p.devices) setDevice(d.id || d.device, d);
    }
    if (p.presence) state.presence = Object.assign(state.presence, p.presence);
    if (p.pose) state.pose = Object.assign(state.pose, p.pose);
    if (p.ai) state.ai = Object.assign(state.ai, p.ai);
}
if (topic === 'home/ai/dialog/state') {
    state.ai.last_user = p.user || state.ai.last_user;
    state.ai.last_reply = p.reply || state.ai.last_reply;
    state.ai.emotion = p.emotion || state.ai.emotion;
    state.ai.confidence = Number(p.confidence ?? state.ai.confidence ?? 0);
}
if (topic === 'home/ai/emotion/state') {
    state.ai.emotion = p.emotion || state.ai.emotion;
    state.ai.confidence = Number(p.confidence ?? state.ai.confidence ?? 0);
}
if (topic === 'home/vision/person/state') {
    state.presence.person_detected = !!(p.person_detected ?? p.detected);
    state.presence.person_count = Number(p.count ?? p.person_count ?? 0);
    state.presence.room = p.room || p.location || state.presence.room || '';
}
if (topic === 'home/vision/emotion/state') {
    if (p.face_detected !== undefined || p.face_count !== undefined) {
        state.presence.person_detected = !!p.face_detected;
        state.presence.person_count = Number(p.face_count ?? (p.face_detected ? 1 : 0));
    }
    state.presence.emotion = p.emotion || state.presence.emotion || 'unknown';
    state.presence.confidence = Number(p.confidence ?? state.presence.confidence ?? 0);
    state.presence.known = !!(p.known ?? p.face_known ?? state.presence.known);
    state.presence.stranger = !!(p.stranger ?? p.unknown ?? state.presence.stranger);
    state.presence.name = p.name || p.member || state.presence.name || '';
    state.presence.room = p.room || p.location || state.presence.room || '';
}
if (topic === 'home/vision/pose/state') {
    state.pose.pose = p.pose || state.pose.pose || 'unknown';
    state.pose.fall_suspected = !!p.fall_suspected;
    state.pose.fall_confirmed = !!p.fall_confirmed;
    state.pose.still_seconds = Number(p.still_seconds ?? 0);
    state.pose.confidence = Number(p.confidence ?? 0);
}
if (topicToDevice[topic]) {
    const id = topicToDevice[topic];
    const cmd = p.cmd || p.action || '';
    let on = cmdToOn(cmd);
    if (on === undefined) on = boolValue(p.on ?? p.power ?? p.state);
    const patch = { updated_at: nowText() };
    if (on !== undefined) patch.on = on;
    if (cmd === 'set_brightness' || p.brightness !== undefined) patch.brightness = Number(p.value ?? p.brightness ?? 0);
    if (cmd === 'set_mode' || p.mode !== undefined) patch.mode = String(p.value ?? p.mode ?? '');
    setDevice(id, patch);
}

state.lastTopic = topic || state.lastTopic;
state.updatedAt = nowText();
flow.set('rk_home_state', state);
flow.set('rk_chat_messages', messages);

const devices = Object.values(state.devices);
const onDevices = devices.filter(d => d.on).map(d => d.name);
const presenceText = state.presence.person_detected
    ? (state.presence.stranger ? `检测到 ${state.presence.person_count || 1} 人，可能有陌生人`
       : (state.presence.name ? `检测到 ${state.presence.name}` : `检测到 ${state.presence.person_count || 1} 人`))
    : '家中无人';
const emotionText = state.presence.emotion && state.presence.emotion !== 'unknown'
    ? `${state.presence.emotion} / ${Math.round(Number(state.presence.confidence || 0) * 100)}%`
    : '未知';

const dashboard = {
    updatedAt: state.updatedAt,
    lastTopic: state.lastTopic,
    presenceText,
    strangerText: state.presence.stranger ? '有陌生人风险' : '未发现陌生人',
    memberText: state.presence.name || (state.presence.person_detected ? '已检测到人员' : '无人'),
    emotionText,
    fallText: state.pose.fall_confirmed ? '已确认摔倒' : (state.pose.fall_suspected ? '疑似摔倒' : '正常'),
    aiEmotion: state.ai.emotion || 'unknown',
    aiConfidencePct: Math.round(Number(state.ai.confidence || 0) * 100),
    onDeviceText: onDevices.length ? onDevices.join('、') : '暂无设备开启',
    devices,
    messages
};

return [
    { payload: dashboard },
    { payload: dashboard },
    { payload: dashboard }
];
"""


ROUTER_FUNCTION = r"""
let p = msg.payload || {};
const now = new Date().toISOString();

function mqtt(topic, payload) {
    return { topic, payload: JSON.stringify(payload) };
}

if (p.kind === 'remote_text') {
    const text = String(p.text || '').trim();
    if (!text) return null;
    return [mqtt('home/remote/user/message', {
        text,
        sender: 'owner',
        source: 'node_red_dashboard',
        request_id: `${Date.now()}_${Math.random().toString(16).slice(2)}`,
        ts: now
    }), null];
}

const topics = {
    livingroom_light: 'home/livingroom/light/set',
    curtain: 'home/curtain/set',
    fan: 'home/fan/set',
    ambient_light: 'home/ambient/light/set',
    speaker: 'home/speaker/set'
};

if (p.kind === 'device_toggle' && topics[p.device]) {
    const cmd = p.action || 'turn_on';
    return [mqtt(topics[p.device], {
        device: p.device,
        cmd,
        value: cmd === 'turn_on',
        source: 'node_red_dashboard',
        ts: now
    }), null];
}

if (p.kind === 'ambient_mode') {
    return [mqtt('home/ambient/light/set', {
        device: 'ambient_light',
        cmd: 'set_mode',
        value: p.mode,
        source: 'node_red_dashboard',
        ts: now
    }), null];
}

if (p.kind === 'quick_status') {
    return [mqtt('home/remote/user/message', {
        text: '告诉我家里面现在有没有人、设备开启情况、是否有陌生人，家庭成员在的话心情怎么样',
        sender: 'owner',
        source: 'node_red_dashboard',
        request_id: `${Date.now()}_${Math.random().toString(16).slice(2)}`,
        ts: now
    }), null];
}

if (p.kind === 'clear_chat') {
    flow.set('rk_chat_messages', []);
    return [null, { topic:'dashboard/refresh', payload:{} }];
}

return [null, null];
"""


OVERVIEW_TEMPLATE = r"""
<template>
  <div class="rh-overview">
    <div class="rh-title">
      <div>
        <div class="rh-main-title">RK3588 远程家庭管家</div>
        <div class="rh-sub-title">MQTT 远程对话 / 家庭状态 / 外设控制</div>
      </div>
      <div class="rh-time">更新：{{msg.payload.updatedAt || '等待数据'}}</div>
    </div>
    <div class="rh-grid">
      <div class="rh-card">
        <div class="rh-label">家中状态</div>
        <div class="rh-value">{{msg.payload.presenceText}}</div>
        <div class="rh-note">{{msg.payload.memberText}}</div>
      </div>
      <div class="rh-card">
        <div class="rh-label">安全</div>
        <div class="rh-value" :class="{'rh-danger': msg.payload.strangerText !== '未发现陌生人'}">{{msg.payload.strangerText}}</div>
        <div class="rh-note">姿态：{{msg.payload.fallText}}</div>
      </div>
      <div class="rh-card">
        <div class="rh-label">成员情绪</div>
        <div class="rh-value">{{msg.payload.emotionText}}</div>
        <div class="rh-note">AI 情绪：{{msg.payload.aiEmotion}} / {{msg.payload.aiConfidencePct}}%</div>
      </div>
      <div class="rh-card">
        <div class="rh-label">开启设备</div>
        <div class="rh-value small">{{msg.payload.onDeviceText}}</div>
        <div class="rh-note">Topic：{{msg.payload.lastTopic || '-'}}</div>
      </div>
    </div>
  </div>
</template>
<style>
.rh-overview{height:100%;box-sizing:border-box;padding:20px;border-radius:18px;background:linear-gradient(135deg,#1f2937,#2563eb);color:#fff;font-family:"Microsoft YaHei",sans-serif;box-shadow:0 14px 34px rgba(20,50,80,.18)}
.rh-title{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}
.rh-main-title{font-size:28px;font-weight:900}
.rh-sub-title{margin-top:6px;font-size:14px;opacity:.86}
.rh-time{font-size:13px;opacity:.85;white-space:nowrap}
.rh-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:18px}
.rh-card{border-radius:16px;background:rgba(255,255,255,.14);padding:14px;min-height:92px}
.rh-label{font-size:13px;opacity:.8}
.rh-value{font-size:22px;font-weight:900;margin-top:10px;line-height:1.25}
.rh-value.small{font-size:18px}
.rh-note{font-size:13px;opacity:.78;margin-top:8px}
.rh-danger{color:#ffd166}
</style>
"""


DEVICES_TEMPLATE = r"""
<template>
  <div class="rh-devices">
    <div class="rh-section-title">外设实时状态</div>
    <div class="rh-device-list">
      <div class="rh-device" v-for="d in (msg.payload.devices || [])" :key="d.id">
        <div>
          <div class="rh-device-name">{{d.name}}</div>
          <div class="rh-device-meta">
            {{d.on ? '已开启' : '已关闭'}}
            <span v-if="d.brightness"> · 亮度 {{d.brightness}}</span>
            <span v-if="d.mode"> · 模式 {{modeName(d.mode)}}</span>
          </div>
        </div>
        <button class="rh-switch" :class="{on:d.on}" @click="toggle(d)">
          <span></span>
        </button>
      </div>
    </div>
    <div class="rh-mode-row">
      <button @click="ambient('quiet')">氛围灯 安静</button>
      <button @click="ambient('dynamic')">氛围灯 动感</button>
      <button @click="ambient('cool')">氛围灯 酷炫</button>
    </div>
  </div>
</template>
<script>
export default {
  methods: {
    toggle(d) {
      this.send({ payload: { kind:'device_toggle', device:d.id, action:d.on ? 'turn_off' : 'turn_on' } })
    },
    ambient(mode) {
      this.send({ payload: { kind:'ambient_mode', mode } })
    },
    modeName(mode) {
      return {quiet:'安静模式', dynamic:'动感模式', cool:'酷炫模式'}[mode] || mode
    }
  }
}
</script>
<style>
.rh-devices{height:100%;box-sizing:border-box;padding:18px;border-radius:18px;background:#fff;font-family:"Microsoft YaHei",sans-serif;box-shadow:0 10px 24px rgba(0,0,0,.08)}
.rh-section-title{font-size:20px;font-weight:900;color:#111827;margin-bottom:12px}
.rh-device-list{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.rh-device{display:flex;justify-content:space-between;align-items:center;padding:13px 14px;border-radius:14px;background:#f8fafc;border:1px solid #eef2f7}
.rh-device-name{font-size:17px;font-weight:800;color:#1f2937}
.rh-device-meta{font-size:13px;color:#6b7280;margin-top:4px}
.rh-switch{width:56px;height:30px;border:0;border-radius:99px;background:#d1d5db;padding:3px;transition:.2s;cursor:pointer}
.rh-switch span{display:block;width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 1px 5px rgba(0,0,0,.25);transition:.2s}
.rh-switch.on{background:#22c55e}
.rh-switch.on span{transform:translateX(26px)}
.rh-mode-row{display:flex;gap:10px;margin-top:14px}
.rh-mode-row button{border:0;border-radius:999px;background:#eef2ff;color:#1d4ed8;padding:9px 14px;font-weight:800;cursor:pointer}
</style>
"""


CHAT_TEMPLATE = r"""
<template>
  <div class="rh-chat">
    <div class="rh-chat-head">
      <div>
        <div class="rh-section-title">远程对话</div>
        <div class="rh-chat-sub">通过 MQTT 和 RK3588 家庭助手对话，支持查询家庭状态和控制外设</div>
      </div>
      <button class="rh-clear" @click="clearChat">清空</button>
    </div>
    <div class="rh-messages" ref="list">
      <div v-for="m in (msg.payload.messages || [])" :key="m.id" class="rh-msg" :class="m.role === 'user' ? 'user' : 'assistant'">
        <div class="rh-avatar">{{m.role === 'user' ? '我' : '智'}}</div>
        <div class="rh-bubble-wrap">
          <div class="rh-name">{{m.name || (m.role === 'user' ? '主人' : '小智')}} · {{m.time || ''}}</div>
          <div class="rh-bubble">{{m.text}}</div>
        </div>
      </div>
    </div>
    <div class="rh-quick">
      <button @click="quickStatus">查询家里状态</button>
      <button @click="draft='打开客厅灯'; sendText()">打开客厅灯</button>
      <button @click="draft='关闭客厅灯'; sendText()">关闭客厅灯</button>
      <button @click="draft='打开窗帘'; sendText()">打开窗帘</button>
    </div>
    <div class="rh-input-row">
      <input v-model="draft" @keydown.enter="sendText" placeholder="输入远程指令，例如：家里现在有没有人？或者：打开氛围灯" />
      <button @click="sendText">发送</button>
    </div>
  </div>
</template>
<script>
export default {
  data() {
    return { draft: '' }
  },
  updated() {
    this.$nextTick(() => {
      const el = this.$refs.list
      if (el) el.scrollTop = el.scrollHeight
    })
  },
  methods: {
    sendText() {
      const text = (this.draft || '').trim()
      if (!text) return
      this.send({ payload: { kind:'remote_text', text } })
      this.draft = ''
    },
    quickStatus() {
      this.send({ payload: { kind:'quick_status' } })
    },
    clearChat() {
      this.send({ payload: { kind:'clear_chat' } })
    }
  }
}
</script>
<style>
.rh-chat{height:100%;box-sizing:border-box;padding:18px;border-radius:18px;background:#eef2f7;font-family:"Microsoft YaHei",sans-serif;display:flex;flex-direction:column;box-shadow:0 10px 24px rgba(0,0,0,.08)}
.rh-chat-head{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:10px}
.rh-section-title{font-size:20px;font-weight:900;color:#111827}
.rh-chat-sub{font-size:13px;color:#6b7280;margin-top:4px}
.rh-clear{border:0;border-radius:999px;background:#e5e7eb;color:#374151;padding:7px 12px;font-weight:800;cursor:pointer}
.rh-messages{flex:1;overflow:auto;padding:12px;border-radius:16px;background:linear-gradient(180deg,#f8fafc,#e8edf5)}
.rh-msg{display:flex;gap:10px;margin:12px 0;align-items:flex-start}
.rh-msg.user{flex-direction:row-reverse}
.rh-avatar{width:36px;height:36px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-weight:900;color:#fff;background:#64748b;flex:0 0 auto}
.rh-msg.user .rh-avatar{background:#22c55e}
.rh-bubble-wrap{max-width:72%}
.rh-msg.user .rh-bubble-wrap{text-align:right}
.rh-name{font-size:12px;color:#64748b;margin:0 4px 4px}
.rh-bubble{display:inline-block;text-align:left;border-radius:14px;background:#fff;color:#111827;padding:11px 13px;font-size:16px;line-height:1.55;box-shadow:0 2px 8px rgba(0,0,0,.06)}
.rh-msg.user .rh-bubble{background:#95ec69}
.rh-quick{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.rh-quick button{border:0;border-radius:999px;background:#fff;color:#2563eb;padding:8px 12px;font-weight:800;cursor:pointer}
.rh-input-row{display:flex;gap:10px;margin-top:10px}
.rh-input-row input{flex:1;border:1px solid #d1d5db;border-radius:12px;padding:12px 14px;font-size:16px;outline:none}
.rh-input-row button{border:0;border-radius:12px;background:#2563eb;color:white;font-size:16px;font-weight:900;padding:0 22px;cursor:pointer}
</style>
"""


def build_flow(config: dict[str, Any]) -> list[dict[str, Any]]:
    ids = {
        "tab": "rk_home_tab_001",
        "page": "rk_home_page_001",
        "overview_group": "rk_home_group_overview",
        "devices_group": "rk_home_group_devices",
        "chat_group": "rk_home_group_chat",
        "mqtt_in": "rk_home_mqtt_in",
        "mqtt_out": "rk_home_mqtt_out",
        "aggregator": "rk_home_aggregator",
        "router": "rk_home_router",
        "inject": "rk_home_refresh",
        "overview": "rk_home_overview_ui",
        "devices": "rk_home_devices_ui",
        "chat": "rk_home_chat_ui",
    }
    page = {
        "id": ids["page"],
        "type": "ui-page",
        "name": "RK3588远程家庭管家",
        "ui": config["base"]["id"],
        "path": "/rk3588-home-manager",
        "icon": "home",
        "layout": "grid",
        "theme": config["theme"]["id"],
        "order": 1,
        "className": "",
        "visible": True,
        "disabled": False,
    }
    groups = [
        {"id": ids["overview_group"], "type": "ui-group", "name": "家庭状态", "page": ids["page"], "width": "12", "height": "3", "order": 1, "showTitle": False, "className": "", "visible": "true", "disabled": "false"},
        {"id": ids["devices_group"], "type": "ui-group", "name": "设备状态", "page": ids["page"], "width": "12", "height": "5", "order": 2, "showTitle": False, "className": "", "visible": "true", "disabled": "false"},
        {"id": ids["chat_group"], "type": "ui-group", "name": "远程对话", "page": ids["page"], "width": "12", "height": "9", "order": 3, "showTitle": False, "className": "", "visible": "true", "disabled": "false"},
    ]
    return [
        {"id": ids["tab"], "type": "tab", "label": "RK3588远程家庭管家", "disabled": False, "info": "Remote MQTT chat and smart-home dashboard for RK3588."},
        {
            "id": ids["mqtt_in"], "type": "mqtt in", "z": ids["tab"], "name": "订阅家庭MQTT home/#", "topic": "home/#", "qos": "0", "datatype": "auto-detect", "broker": config["broker"]["id"], "nl": False, "rap": True, "rh": 0, "inputs": 0, "x": 170, "y": 120, "wires": [[ids["aggregator"]]]
        },
        {
            "id": ids["inject"], "type": "inject", "z": ids["tab"], "name": "启动刷新", "props": [{"p": "payload"}, {"p": "topic", "vt": "str"}], "repeat": "", "crontab": "", "once": True, "onceDelay": "0.5", "topic": "dashboard/refresh", "payload": "{}", "payloadType": "json", "x": 150, "y": 180, "wires": [[ids["aggregator"]]]
        },
        {
            "id": ids["aggregator"], "type": "function", "z": ids["tab"], "name": "整理远程家庭状态", "func": AGGREGATOR_FUNCTION, "outputs": 3, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 410, "y": 140, "wires": [[ids["overview"]], [ids["devices"]], [ids["chat"]]]
        },
        {
            "id": ids["router"], "type": "function", "z": ids["tab"], "name": "远程消息和设备命令路由", "func": ROUTER_FUNCTION, "outputs": 2, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 420, "y": 340, "wires": [[ids["mqtt_out"]], [ids["aggregator"]]]
        },
        {
            "id": ids["mqtt_out"], "type": "mqtt out", "z": ids["tab"], "name": "发布远程命令", "topic": "", "qos": "1", "retain": "false", "respTopic": "", "contentType": "", "userProps": "", "correl": "", "expiry": "", "broker": config["broker"]["id"], "x": 690, "y": 340, "wires": []
        },
        {
            "id": ids["overview"], "type": "ui-template", "z": ids["tab"], "group": ids["overview_group"], "page": "", "ui": "", "name": "家庭状态总览", "order": 1, "width": "12", "height": "4", "format": OVERVIEW_TEMPLATE, "storeOutMessages": True, "passthru": False, "resendOnRefresh": True, "templateScope": "local", "className": "", "x": 710, "y": 100, "wires": [[]]
        },
        {
            "id": ids["devices"], "type": "ui-template", "z": ids["tab"], "group": ids["devices_group"], "page": "", "ui": "", "name": "外设状态和控制", "order": 1, "width": "12", "height": "5", "format": DEVICES_TEMPLATE, "storeOutMessages": True, "passthru": False, "resendOnRefresh": True, "templateScope": "local", "className": "", "x": 710, "y": 160, "wires": [[ids["router"]]]
        },
        {
            "id": ids["chat"], "type": "ui-template", "z": ids["tab"], "group": ids["chat_group"], "page": "", "ui": "", "name": "微信式远程对话", "order": 1, "width": "12", "height": "9", "format": CHAT_TEMPLATE, "storeOutMessages": True, "passthru": False, "resendOnRefresh": True, "templateScope": "local", "className": "", "x": 710, "y": 220, "wires": [[ids["router"]]]
        },
        page,
        *groups,
        config["broker"],
        config["base"],
        config["theme"],
        config["global"],
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=r"C:\Users\wsj\Downloads\flows (5).json")
    parser.add_argument("--output", default=r"E:\嵌入式比赛\node_red_remote_chat_flow.json")
    args = parser.parse_args()

    config = ensure_config(load_existing_config(Path(args.source)))
    flow = build_flow(config)
    output = Path(args.output)
    output.write_text(json.dumps(flow, ensure_ascii=False, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
