// One shared tooltip, shown on hover and on keyboard focus.
import { $, clear, el } from "./util.js";

const tip = $("tip");
export function showTip(target, value, label, keyColor) {
  clear(tip);
  tip.appendChild(el("strong", { text: value }));
  tip.appendChild(el("span", { text: label }));
  if (keyColor) {
    var k = el("div", { "class": "key" }, [el("i"), el("span", { text: "Calls" })]);
    k.firstChild.style.background = keyColor;
    tip.appendChild(k);
  }
  tip.classList.add("on");
  var r = target.getBoundingClientRect(), tr = tip.getBoundingClientRect();
  var x = Math.min(Math.max(8, r.left + r.width / 2 - tr.width / 2), window.innerWidth - tr.width - 8);
  var y = r.top - tr.height - 8; if (y < 8) y = r.bottom + 8;
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
export function hideTip() { tip.classList.remove("on"); }
