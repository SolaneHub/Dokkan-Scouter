/**
 * Minimal in-memory DOM & browser globals harness for zero-dependency Node.js tests.
 * Uses only Node.js built-ins (node:fs, node:path).
 */

import fs from 'node:fs';
import path from 'node:path';

const VOID_TAGS = new Set([
  'area',
  'base',
  'br',
  'col',
  'embed',
  'hr',
  'img',
  'input',
  'link',
  'meta',
  'param',
  'source',
  'track',
  'wbr',
]);

/**
 * Decodes basic HTML entities in parsed text/attributes.
 * @param {string} text
 * @returns {string}
 */
function decodeEntities(text) {
  return String(text ?? '')
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&#39;', "'")
    .replaceAll('&apos;', "'")
    .replaceAll('&amp;', '&');
}

/**
 * Converts camelCase dataset key to kebab-case data-* attribute name.
 * @param {string} key
 * @returns {string}
 */
function camelToKebab(key) {
  return key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);
}

/**
 * Converts kebab-case data-* suffix to camelCase dataset key.
 * @param {string} key
 * @returns {string}
 */
function _kebabToCamel(key) {
  return key.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
}

/**
 * Resolves `<!-- @include relative/path -->` directives recursively.
 * @param {string} entryPath
 * @returns {string}
 */
export function assembleHtmlWithIncludes(entryPath) {
  const absPath = path.resolve(entryPath);
  const baseDir = path.dirname(absPath);
  const raw = fs.readFileSync(absPath, 'utf8');
  return raw.replace(/<!--\s*@include\s+([^\s]+)\s*-->/g, (_, rel) => {
    const target = path.resolve(baseDir, rel);
    return assembleHtmlWithIncludes(target);
  });
}

export class FakeEvent {
  /**
   * @param {string} type
   * @param {{ bubbles?: boolean, cancelable?: boolean }} [init]
   */
  constructor(type, init = {}) {
    this.type = String(type);
    this.bubbles = Boolean(init.bubbles);
    this.cancelable = Boolean(init.cancelable);
    this.defaultPrevented = false;
    this.propagationStopped = false;
    /** @type {unknown} */
    this.target = null;
    /** @type {unknown} */
    this.currentTarget = null;
    this.key = init.key ?? '';
    this.metaKey = Boolean(init.metaKey);
    this.ctrlKey = Boolean(init.ctrlKey);
    this.shiftKey = Boolean(init.shiftKey);
  }

  preventDefault() {
    if (this.cancelable) {
      this.defaultPrevented = true;
    }
  }

  stopPropagation() {
    this.propagationStopped = true;
  }
}

export class FakeCustomEvent extends FakeEvent {
  /**
   * @param {string} type
   * @param {{ bubbles?: boolean, cancelable?: boolean, detail?: unknown }} [init]
   */
  constructor(type, init = {}) {
    super(type, init);
    this.detail = init.detail ?? null;
  }
}

export class FakeStorage {
  constructor() {
    /** @type {Map<string, string>} */
    this._map = new Map();
  }

  get length() {
    return this._map.size;
  }

  /** @param {string} key */
  getItem(key) {
    const k = String(key);
    return this._map.has(k) ? (this._map.get(k) ?? null) : null;
  }

  /**
   * @param {string} key
   * @param {string} value
   */
  setItem(key, value) {
    this._map.set(String(key), String(value));
  }

  /** @param {string} key */
  removeItem(key) {
    this._map.delete(String(key));
  }

  clear() {
    this._map.clear();
  }

  /** @param {number} index */
  key(index) {
    return [...this._map.keys()][index] ?? null;
  }
}

const CLASS_TOKEN_SPLIT_RE = /\s+/;
const PSEUDO_NOT_RE = /:not\(([^)]+)\)/;
const SINGLE_WHITESPACE_RE = /\s/;
const HTML_BODY_CONTENT_RE = /<body[^>]*>([\s\S]*?)<\/body>/i;

class FakeClassList {
  /** @param {FakeElement} el */
  constructor(el) {
    this._el = el;
  }

  /** @returns {string[]} */
  _tokens() {
    const raw = this._el._attributes.get('class') ?? '';
    return raw.trim() ? raw.trim().split(CLASS_TOKEN_SPLIT_RE) : [];
  }

  /** @param {string[]} tokens */
  _save(tokens) {
    this._el._attributes.set('class', tokens.join(' '));
  }

  get length() {
    return this._tokens().length;
  }

  /** @param {...string} names */
  add(...names) {
    const set = new Set(this._tokens());
    for (const n of names) {
      if (n) set.add(String(n));
    }
    this._save([...set]);
  }

  /** @param {...string} names */
  remove(...names) {
    const drop = new Set(names.map(String));
    this._save(this._tokens().filter((t) => !drop.has(t)));
  }

  /** @param {string} name */
  contains(name) {
    return this._tokens().includes(String(name));
  }

  /**
   * @param {string} name
   * @param {boolean} [force]
   * @returns {boolean}
   */
  toggle(name, force) {
    const key = String(name);
    const has = this.contains(key);
    const next = force === undefined ? !has : Boolean(force);
    if (next) {
      this.add(key);
    } else {
      this.remove(key);
    }
    return next;
  }

  /**
   * @param {string} oldName
   * @param {string} newName
   */
  replace(oldName, newName) {
    if (!this.contains(oldName)) return false;
    this.remove(oldName);
    this.add(newName);
    return true;
  }

  /** @param {number} index */
  item(index) {
    return this._tokens()[index] ?? null;
  }

  toString() {
    return this._el._attributes.get('class') ?? '';
  }

  [Symbol.iterator]() {
    return this._tokens()[Symbol.iterator]();
  }
}

class FakeStyle {
  constructor() {
    /** @type {Map<string, string>} */
    this._props = new Map();
    // biome-ignore lint/correctness/noConstructorReturn: Proxy-backed CSSStyleDeclaration mock
    return new Proxy(this, {
      get(target, prop, receiver) {
        if (typeof prop === 'string' && !(prop in target)) {
          return target._props.get(prop) ?? '';
        }
        return Reflect.get(target, prop, receiver);
      },
      set(target, prop, value, receiver) {
        if (typeof prop === 'string' && !(prop in target)) {
          target._props.set(prop, String(value ?? ''));
          return true;
        }
        return Reflect.set(target, prop, value, receiver);
      },
    });
  }

  /**
   * @param {string} name
   * @param {string} value
   */
  setProperty(name, value) {
    this._props.set(String(name), String(value ?? ''));
  }

  /** @param {string} name */
  getPropertyValue(name) {
    return this._props.get(String(name)) ?? '';
  }

  /** @param {string} name */
  removeProperty(name) {
    const old = this._props.get(String(name)) ?? '';
    this._props.delete(String(name));
    return old;
  }
}

/**
 * Matches a single simple CSS selector chunk (tag, #id, .class, [attr], [attr="val"]).
 * @param {FakeElement} el
 * @param {string} simple
 * @returns {boolean}
 */
function matchesSimpleSelector(el, simple) {
  let rest = simple.trim();
  if (!rest || rest === '*') return Boolean(rest);

  // Attribute selectors: [attr] or [attr="val"] or [attr='val'] or [attr=val]
  const attrRe = /\[([^\]=~|^$*]+)(?:=([^\]]*))?\]/g;
  for (const attrMatch of rest.matchAll(attrRe)) {
    const [, rawAttrName, rawVal] = attrMatch;
    const attrName = rawAttrName.trim();
    if (rawVal === undefined) {
      if (!el.hasAttribute(attrName)) return false;
    } else {
      const expected = rawVal.trim().replace(/^["']|["']$/g, '');
      if (el.getAttribute(attrName) !== expected) return false;
    }
  }
  rest = rest.replace(attrRe, '');

  // Pseudo-classes we minimally understand
  if (rest.includes(':not(')) {
    const notMatch = rest.match(PSEUDO_NOT_RE);
    if (notMatch) {
      if (matchesSimpleSelector(el, notMatch[1])) return false;
      rest = rest.replace(notMatch[0], '');
    }
  }
  if (rest.includes(':popover-open')) {
    if (!el._popoverOpen) return false;
    rest = rest.replace(':popover-open', '');
  }

  // ID selector
  const idMatches = rest.match(/#([a-zA-Z0-9_-]+)/g);
  if (idMatches) {
    for (const m of idMatches) {
      if (el.id !== m.slice(1)) return false;
    }
    rest = rest.replace(/#([a-zA-Z0-9_-]+)/g, '');
  }

  // Class selectors
  const classMatches = rest.match(/\.([a-zA-Z0-9_-]+)/g);
  if (classMatches) {
    for (const m of classMatches) {
      if (!el.classList.contains(m.slice(1))) return false;
    }
    rest = rest.replace(/\.([a-zA-Z0-9_-]+)/g, '');
  }

  // Tag selector
  const tag = rest.trim().toUpperCase();
  if (tag && el.tagName !== tag) {
    return false;
  }

  return true;
}

/**
 * Splits a selector group on descendant whitespace outside quotes and brackets.
 * @param {string} group
 * @returns {string[]}
 */
function splitDescendantParts(group) {
  /** @type {string[]} */
  const parts = [];
  let buf = '';
  let inQuote = '';
  let bracketDepth = 0;
  for (const ch of group) {
    if (inQuote) {
      buf += ch;
      if (ch === inQuote) inQuote = '';
    } else if (ch === '"' || ch === "'") {
      inQuote = ch;
      buf += ch;
    } else if (ch === '[') {
      bracketDepth += 1;
      buf += ch;
    } else if (ch === ']') {
      bracketDepth = Math.max(0, bracketDepth - 1);
      buf += ch;
    } else if (SINGLE_WHITESPACE_RE.test(ch) && bracketDepth === 0) {
      if (buf.trim()) parts.push(buf.trim());
      buf = '';
    } else {
      buf += ch;
    }
  }
  if (buf.trim()) parts.push(buf.trim());
  return parts;
}

/**
 * Matches a selector (with descendant spaces and comma lists) against an element.
 * @param {FakeElement} el
 * @param {string} selector
 * @returns {boolean}
 */
function matchesSelector(el, selector) {
  const groups = String(selector ?? '')
    .split(',')
    .map((g) => g.trim())
    .filter(Boolean);
  for (const group of groups) {
    const parts = splitDescendantParts(group);
    if (parts.length === 0) continue;
    if (!matchesSimpleSelector(el, parts.at(-1))) continue;
    let cur = el.parentElement;
    let idx = parts.length - 2;
    while (idx >= 0 && cur) {
      if (matchesSimpleSelector(cur, parts[idx])) {
        idx -= 1;
      }
      cur = cur.parentElement;
    }
    if (idx < 0) return true;
  }
  return false;
}

/**
 * Recursively collects all descendant FakeElements in document order.
 * @param {FakeElement} root
 * @param {FakeElement[]} out
 */
function collectElements(root, out) {
  for (const child of root.children) {
    out.push(child);
    collectElements(child, out);
  }
}

/**
 * Parses an HTML fragment into FakeElement / text nodes and appends to parent.
 * Sufficient for real templates in web/js/* and assets/ui/*.
 * @param {FakeDocument} doc
 * @param {FakeElement} parent
 * @param {string} html
 */
function parseHtmlInto(doc, parent, html) {
  const src = String(html ?? '').replace(/<!--[\s\S]*?-->/g, '');
  const tokenRe =
    /<\/?([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^"'<>/=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?)*)\s*(\/?)>|([^<]+)/g;
  /** @type {FakeElement[]} */
  const stack = [parent];
  for (const match of src.matchAll(tokenRe)) {
    const [full, tagName, attrsStr, selfClose, textChunk] = match;
    const current = stack.at(-1);
    if (textChunk !== undefined) {
      const decoded = decodeEntities(textChunk);
      if (decoded.length > 0) {
        current._textNodes.push(decoded);
        current.childNodes.push({ nodeType: 3, textContent: decoded, parentNode: current });
      }
      continue;
    }

    const isClose = full.startsWith('</');
    const upperTag = tagName.toUpperCase();
    if (isClose) {
      for (let i = stack.length - 1; i > 0; i -= 1) {
        if (stack[i].tagName === upperTag) {
          stack.length = i;
          break;
        }
      }
      continue;
    }

    const el = doc.createElement(tagName);
    if (attrsStr) {
      const attrRe =
        /([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
      for (const aMatch of attrsStr.matchAll(attrRe)) {
        const [, aName, v2, v3, v4] = aMatch;
        const aVal = v2 ?? v3 ?? v4 ?? '';
        el.setAttribute(aName, decodeEntities(aVal));
      }
    }
    current.appendChild(el);
    if (!(selfClose || VOID_TAGS.has(tagName.toLowerCase()))) {
      stack.push(el);
    }
  }
}

export class FakeElement {
  /**
   * @param {string} tagName
   * @param {FakeDocument} ownerDocument
   */
  constructor(tagName, ownerDocument) {
    this.nodeType = 1;
    this.tagName = String(tagName).toUpperCase();
    this.ownerDocument = ownerDocument;
    /** @type {Map<string, string>} */
    this._attributes = new Map();
    /** @type {FakeElement[]} */
    this.children = [];
    /** @type {Array<FakeElement | { nodeType: number, textContent: string, parentNode: FakeElement }>} */
    this.childNodes = [];
    /** @type {string[]} */
    this._textNodes = [];
    /** @type {FakeElement | null} */
    this.parentNode = null;
    /** @type {FakeElement | null} */
    this.parentElement = null;
    /** @type {Map<string, Set<Function>>} */
    this._listeners = new Map();
    this.classList = new FakeClassList(this);
    this.style = new FakeStyle();
    this._popoverOpen = false;
    this.open = false;
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this.scrollTop = 0;
    this.scrollHeight = 0;
    /** @type {FileList | Array<unknown> | null} */
    this.files = null;

    this.dataset = new Proxy(
      {},
      {
        get: (_, prop) => {
          if (typeof prop !== 'string') return;
          return this._attributes.get(`data-${camelToKebab(prop)}`);
        },
        set: (_, prop, value) => {
          if (typeof prop !== 'string') return false;
          this.setAttribute(`data-${camelToKebab(prop)}`, String(value));
          return true;
        },
        deleteProperty: (_, prop) => {
          if (typeof prop !== 'string') return false;
          this.removeAttribute(`data-${camelToKebab(prop)}`);
          return true;
        },
        has: (_, prop) => {
          if (typeof prop !== 'string') return false;
          return this._attributes.has(`data-${camelToKebab(prop)}`);
        },
      }
    );
  }

  get id() {
    return this._attributes.get('id') ?? '';
  }

  set id(val) {
    this.setAttribute('id', String(val ?? ''));
  }

  get className() {
    return this._attributes.get('class') ?? '';
  }

  set className(val) {
    this.setAttribute('class', String(val ?? ''));
  }

  get hidden() {
    return this._attributes.has('hidden');
  }

  set hidden(val) {
    if (val) {
      this._attributes.set('hidden', '');
    } else {
      this._attributes.delete('hidden');
    }
  }

  get disabled() {
    return this._attributes.has('disabled');
  }

  set disabled(val) {
    if (val) {
      this._attributes.set('disabled', '');
    } else {
      this._attributes.delete('disabled');
    }
  }

  get checked() {
    if (this._checked !== undefined) return this._checked;
    return this._attributes.has('checked');
  }

  set checked(val) {
    this._checked = Boolean(val);
    if (this._checked) {
      this._attributes.set('checked', '');
    } else {
      this._attributes.delete('checked');
    }
  }

  get value() {
    if (this._value !== undefined) return this._value;
    if (this.tagName === 'SELECT') {
      const opts = this.querySelectorAll('option');
      const sel = opts.find((o) => o.hasAttribute('selected')) ?? opts[0];
      return sel
        ? sel.hasAttribute('value')
          ? (sel.getAttribute('value') ?? '')
          : sel.textContent
        : '';
    }
    return this._attributes.get('value') ?? '';
  }

  set value(val) {
    this._value = String(val ?? '');
    this._attributes.set('value', this._value);
  }

  get selected() {
    if (this._selected !== undefined) return this._selected;
    return this._attributes.has('selected');
  }

  set selected(val) {
    this._selected = Boolean(val);
    if (this._selected) {
      this._attributes.set('selected', '');
    } else {
      this._attributes.delete('selected');
    }
  }

  get selectedOptions() {
    if (this.tagName !== 'SELECT') return [];
    const opts = this.querySelectorAll('option');
    const val = this.value;
    const match = opts.find((o) => o.value === val || o.selected);
    return match ? [match] : opts.slice(0, 1);
  }

  get options() {
    return this.tagName === 'SELECT' ? this.querySelectorAll('option') : [];
  }

  get textContent() {
    let out = '';
    for (const node of this.childNodes) {
      out += node.nodeType === 3 ? node.textContent : node.textContent;
    }
    return out;
  }

  set textContent(val) {
    this._clearChildren();
    const text = String(val ?? '');
    if (text.length > 0) {
      this._textNodes.push(text);
      this.childNodes.push({ nodeType: 3, textContent: text, parentNode: this });
    }
  }

  get innerHTML() {
    return (
      this._rawInnerHtml ??
      this.childNodes.map((n) => (n.nodeType === 3 ? n.textContent : n._serialize())).join('')
    );
  }

  set innerHTML(val) {
    this._clearChildren();
    const html = String(val ?? '');
    this._rawInnerHtml = html;
    if (html) {
      parseHtmlInto(this.ownerDocument, this, html);
    }
  }

  _serialize() {
    const tag = this.tagName.toLowerCase();
    const attrs = [...this._attributes.entries()].map(([k, v]) => ` ${k}="${v}"`).join('');
    if (VOID_TAGS.has(tag)) return `<${tag}${attrs} />`;
    return `<${tag}${attrs}>${this.childNodes.map((n) => (n.nodeType === 3 ? n.textContent : n._serialize())).join('')}</${tag}>`;
  }

  _clearChildren() {
    for (const child of this.children) {
      this.ownerDocument._unregisterSubtree(child);
      child.parentNode = null;
      child.parentElement = null;
    }
    this.children = [];
    this.childNodes = [];
    this._textNodes = [];
    this._rawInnerHtml = '';
  }

  /** @param {string} name */
  getAttribute(name) {
    const k = String(name).toLowerCase();
    return this._attributes.has(k) ? (this._attributes.get(k) ?? '') : null;
  }

  /**
   * @param {string} name
   * @param {string} value
   */
  setAttribute(name, value) {
    const k = String(name).toLowerCase();
    const v = String(value ?? '');
    if (k === 'id') {
      const oldId = this._attributes.get('id');
      if (oldId && this.ownerDocument._byId.get(oldId) === this) {
        this.ownerDocument._byId.delete(oldId);
      }
      this._attributes.set('id', v);
      if (v && this.ownerDocument._isConnected(this)) {
        this.ownerDocument._byId.set(v, this);
      }
      return;
    }
    this._attributes.set(k, v);
  }

  /** @param {string} name */
  removeAttribute(name) {
    const k = String(name).toLowerCase();
    if (k === 'id') {
      const oldId = this._attributes.get('id');
      if (oldId && this.ownerDocument._byId.get(oldId) === this) {
        this.ownerDocument._byId.delete(oldId);
      }
    }
    this._attributes.delete(k);
  }

  /** @param {string} name */
  hasAttribute(name) {
    return this._attributes.has(String(name).toLowerCase());
  }

  /** @param {FakeElement} child */
  appendChild(child) {
    if (child.parentNode) {
      child.remove();
    }
    child.parentNode = this;
    child.parentElement = this;
    this.children.push(child);
    this.childNodes.push(child);
    if (this.ownerDocument._isConnected(this)) {
      this.ownerDocument._registerSubtree(child);
    }
    return child;
  }

  /** @param {...(FakeElement | string)} nodes */
  append(...nodes) {
    for (const n of nodes) {
      if (typeof n === 'string') {
        this._textNodes.push(n);
        this.childNodes.push({ nodeType: 3, textContent: n, parentNode: this });
      } else if (n) {
        this.appendChild(n);
      }
    }
  }

  /** @param {...(FakeElement | string)} nodes */
  prepend(...nodes) {
    for (const n of [...nodes].reverse()) {
      if (typeof n === 'string') {
        this._textNodes.unshift(n);
        this.childNodes.unshift({ nodeType: 3, textContent: n, parentNode: this });
      } else if (n) {
        if (n.parentNode) n.remove();
        n.parentNode = this;
        n.parentElement = this;
        this.children.unshift(n);
        this.childNodes.unshift(n);
        if (this.ownerDocument._isConnected(this)) {
          this.ownerDocument._registerSubtree(n);
        }
      }
    }
  }

  /** @param {...(FakeElement | string)} nodes */
  replaceChildren(...nodes) {
    this._clearChildren();
    this.append(...nodes);
  }

  remove() {
    const p = this.parentNode;
    if (!p) return;
    p.children = p.children.filter((c) => c !== this);
    p.childNodes = p.childNodes.filter((c) => c !== this);
    this.ownerDocument._unregisterSubtree(this);
    this.parentNode = null;
    this.parentElement = null;
  }

  /** @param {unknown} other */
  contains(other) {
    if (other === this) return true;
    for (const c of this.children) {
      if (c.contains(other)) return true;
    }
    return false;
  }

  /** @param {string} selector */
  matches(selector) {
    return matchesSelector(this, selector);
  }

  /** @param {string} selector */
  closest(selector) {
    /** @type {FakeElement | null} */
    let cur = this;
    while (cur) {
      if (cur.matches(selector)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }

  /** @param {string} selector */
  querySelector(selector) {
    const all = [];
    collectElements(this, all);
    return all.find((el) => matchesSelector(el, selector)) ?? null;
  }

  /** @param {string} selector */
  querySelectorAll(selector) {
    const all = [];
    collectElements(this, all);
    return all.filter((el) => matchesSelector(el, selector));
  }

  /**
   * @param {string} type
   * @param {Function} listener
   */
  addEventListener(type, listener) {
    const key = String(type);
    if (!this._listeners.has(key)) this._listeners.set(key, new Set());
    this._listeners.get(key)?.add(listener);
  }

  /**
   * @param {string} type
   * @param {Function} listener
   */
  removeEventListener(type, listener) {
    this._listeners.get(String(type))?.delete(listener);
  }

  /** @param {FakeEvent} event */
  dispatchEvent(event) {
    if (!event.target) event.target = this;
    event.currentTarget = this;
    const set = this._listeners.get(event.type);
    if (set) {
      for (const fn of [...set]) {
        fn.call(this, event);
      }
    }
    if (event.bubbles && !event.propagationStopped && this.parentElement) {
      this.parentElement.dispatchEvent(event);
    }
    return !event.defaultPrevented;
  }

  focus() {
    this.ownerDocument.activeElement = this;
  }

  blur() {
    if (this.ownerDocument.activeElement === this) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
  }

  click() {
    const ev = new FakeEvent('click', { bubbles: true, cancelable: true });
    this.dispatchEvent(ev);
  }

  /**
   * @param {number} start
   * @param {number} end
   */
  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }

  select() {
    /* no-op selection mock */
  }

  showModal() {
    this.open = true;
    this._attributes.set('open', '');
  }

  close() {
    this.open = false;
    this._attributes.delete('open');
  }

  hidePopover() {
    this._popoverOpen = false;
  }
}

export class FakeDocument {
  constructor() {
    /** @type {Map<string, FakeElement>} */
    this._byId = new Map();
    /** @type {Map<string, Set<Function>>} */
    this._listeners = new Map();
    this.documentElement = new FakeElement('html', this);
    this.head = new FakeElement('head', this);
    this.body = new FakeElement('body', this);
    this.documentElement.children.push(this.head, this.body);
    this.documentElement.childNodes.push(this.head, this.body);
    this.head.parentNode = this.documentElement;
    this.head.parentElement = this.documentElement;
    this.body.parentNode = this.documentElement;
    this.body.parentElement = this.documentElement;
    this.activeElement = this.body;
  }

  /** @param {FakeElement} el */
  _isConnected(el) {
    /** @type {FakeElement | null} */
    let cur = el;
    while (cur) {
      if (cur === this.documentElement || cur === this.body || cur === this.head) return true;
      cur = cur.parentElement;
    }
    return false;
  }

  /** @param {FakeElement} root */
  _registerSubtree(root) {
    if (root.id) this._byId.set(root.id, root);
    for (const c of root.children) this._registerSubtree(c);
  }

  /** @param {FakeElement} root */
  _unregisterSubtree(root) {
    if (root.id && this._byId.get(root.id) === root) {
      this._byId.delete(root.id);
    }
    for (const c of root.children) this._unregisterSubtree(c);
  }

  /** @param {string} tagName */
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  /** @param {string} text */
  createTextNode(text) {
    return { nodeType: 3, textContent: String(text ?? ''), parentNode: null };
  }

  /** @param {string} id */
  getElementById(id) {
    return this._byId.get(String(id)) ?? null;
  }

  /** @param {string} selector */
  querySelector(selector) {
    return this.documentElement.querySelector(selector);
  }

  /** @param {string} selector */
  querySelectorAll(selector) {
    return this.documentElement.querySelectorAll(selector);
  }

  /**
   * @param {string} type
   * @param {Function} listener
   */
  addEventListener(type, listener) {
    const key = String(type);
    if (!this._listeners.has(key)) this._listeners.set(key, new Set());
    this._listeners.get(key)?.add(listener);
  }

  /**
   * @param {string} type
   * @param {Function} listener
   */
  removeEventListener(type, listener) {
    this._listeners.get(String(type))?.delete(listener);
  }

  /** @param {FakeEvent} event */
  dispatchEvent(event) {
    if (!event.target) event.target = this;
    event.currentTarget = this;
    const set = this._listeners.get(event.type);
    if (set) {
      for (const fn of [...set]) fn.call(this, event);
    }
    return !event.defaultPrevented;
  }

  /** @param {string} html */
  loadHtml(html) {
    this.body._clearChildren();
    const bodyMatch = String(html ?? '').match(HTML_BODY_CONTENT_RE);
    const bodyContent = bodyMatch ? bodyMatch[1] : String(html ?? '');
    parseHtmlInto(this, this.body, bodyContent);
    this._registerSubtree(this.body);
  }
}

export class FakeMutationObserver {
  observe() {
    /* no-op observer mock */
  }
  disconnect() {
    /* no-op observer mock */
  }
  takeRecords() {
    return [];
  }
}

/**
 * Builds a configurable fetch stub.
 * @param {(url: string, init?: RequestInit) => Promise<unknown> | unknown} handler
 */
export function createFetchStub(handler) {
  return async function fakeFetch(input, init = {}) {
    const url = typeof input === 'string' ? input : String(input?.url ?? input);
    const result = await handler(url, init);
    if (result && typeof result === 'object' && 'ok' in result && 'json' in result) {
      return result;
    }
    const status = result?.status ?? 200;
    const body = result?.body ?? result;
    return {
      ok: status >= 200 && status < 300,
      status,
      async json() {
        return typeof body === 'string' ? JSON.parse(body) : body;
      },
      async text() {
        return typeof body === 'string' ? body : JSON.stringify(body);
      },
    };
  };
}

/**
 * Creates a full Fake DOM environment with optional HTML & fetch stub.
 * @param {{ html?: string, url?: string, fetchHandler?: (url: string, init?: RequestInit) => unknown }} [options]
 */
export function createFakeDom(options = {}) {
  const document = new FakeDocument();
  if (options.html) {
    document.loadHtml(options.html);
  }
  const localStorage = new FakeStorage();
  const parsedUrl = new URL(options.url ?? 'http://127.0.0.1:8000/#events');
  const location = {
    href: parsedUrl.href,
    hash: parsedUrl.hash,
    search: parsedUrl.search,
    pathname: parsedUrl.pathname,
    origin: parsedUrl.origin,
  };
  const fetch = createFetchStub(
    options.fetchHandler ??
      (async (url) => ({ status: 404, body: { ok: false, error: `Unmocked fetch: ${url}` } }))
  );

  /** @type {Map<string, Set<Function>>} */
  const winListeners = new Map();
  const window = {
    document,
    localStorage,
    location,
    fetch,
    navigator: {
      clipboard: {
        writeText: async () => {
          /* no-op clipboard mock */
        },
      },
    },
    CSS: { escape: (s) => String(s).replace(/["\\]/g, '\\$&') },
    HTMLElement: FakeElement,
    HTMLInputElement: FakeElement,
    HTMLSelectElement: FakeElement,
    HTMLDialogElement: FakeElement,
    Element: FakeElement,
    Event: FakeEvent,
    CustomEvent: FakeCustomEvent,
    MutationObserver: FakeMutationObserver,
    URL,
    Blob,
    TextEncoder,
    TextDecoder,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    atob,
    btoa,
    console,
    addEventListener(type, fn) {
      const k = String(type);
      if (!winListeners.has(k)) winListeners.set(k, new Set());
      winListeners.get(k)?.add(fn);
    },
    removeEventListener(type, fn) {
      winListeners.get(String(type))?.delete(fn);
    },
    dispatchEvent(event) {
      const set = winListeners.get(event.type);
      if (set) {
        for (const fn of [...set]) fn.call(window, event);
      }
      return !event.defaultPrevented;
    },
  };
  window.window = window;
  window.globalThis = window;

  /** @type {Record<string, PropertyDescriptor | undefined>} */
  const savedDescriptors = {};
  const installKeys = [
    'document',
    'localStorage',
    'location',
    'fetch',
    'navigator',
    'CSS',
    'HTMLElement',
    'HTMLInputElement',
    'HTMLSelectElement',
    'HTMLDialogElement',
    'Element',
    'Event',
    'CustomEvent',
    'MutationObserver',
    'addEventListener',
    'removeEventListener',
    'dispatchEvent',
  ];

  function installGlobals() {
    for (const k of installKeys) {
      savedDescriptors[k] = Object.getOwnPropertyDescriptor(globalThis, k);
      Object.defineProperty(globalThis, k, {
        value: window[k],
        configurable: true,
        writable: true,
        enumerable: true,
      });
    }
  }

  function restoreGlobals() {
    for (const k of installKeys) {
      const desc = savedDescriptors[k];
      if (!desc) {
        delete globalThis[k];
      } else {
        Object.defineProperty(globalThis, k, desc);
      }
    }
  }

  return {
    window,
    document,
    localStorage,
    location,
    fetch,
    installGlobals,
    restoreGlobals,
  };
}
