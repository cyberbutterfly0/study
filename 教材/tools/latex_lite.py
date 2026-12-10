"""Small, deterministic LaTeX-to-linear-math renderer for the textbook subset.

It deliberately emits ordinary selectable Word runs (including real super/subscript
formatting), not OLE objects and not images. Fractions stay in readable linear form.
Unsupported commands are errors instead of leaking raw LaTeX into a PDF.
"""
from __future__ import annotations

import re


# text, script (None/sub/sup), upright
MathRun = tuple[str, str | None, bool]

GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "eta": "η",
    "theta": "θ", "lambda": "λ", "mu": "μ", "nu": "ν", "pi": "π",
    "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "psi": "ψ",
    "omega": "ω", "chi": "χ", "kappa": "κ", "ell": "ℓ", "varepsilon": "ε",
    "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Pi": "Π", "Gamma": "Γ",
    "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
SYMBOLS = {
    **GREEK, "times": "×", "cdot": "·", "ast": "∗", "approx": "≈",
    "sim": "∼", "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤",
    "ge": "≥", "geq": "≥", "pm": "±", "mp": "∓", "infty": "∞",
    "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "mapsto": "↦",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆",
    "cup": "∪", "cap": "∩", "bigcup": "⋃", "forall": "∀", "exists": "∃",
    "varnothing": "∅", "emptyset": "∅", "mid": "∣", "nmid": "∤", "lvert": "|", "rvert": "|", "lt": "<", "gt": ">",
    "ldots": "…", "cdots": "⋯", "dots": "…", "iint": "∬", "iiint": "∭",
    "neg": "¬", "land": "∧", "lor": "∨", "oplus": "⊕", "otimes": "⊗",
    "leftrightarrow": "↔", "Leftrightarrow": "⇔", "Rightarrow": "⇒",
    "Longrightarrow": "⟹", "Longleftrightarrow": "⟺", "circ": "∘",
    "langle": "⟨", "rangle": "⟩", "prec": "≺", "preceq": "⪯",
    "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉",
    "aleph": "ℵ", "nsubseteq": "⊈", "equiv": "≡", "backslash": "\\",
}
SPACES = {"quad": "  ", "qquad": "    ", ",": " ", ";": " ", ":": " ", " ": " ", "\\": "\n"}


class LatexError(ValueError):
    pass


def _merge(out: list[MathRun], text: str, script: str | None = None, upright: bool = False) -> None:
    if not text:
        return
    if out and out[-1][1:] == (script, upright):
        out[-1] = (out[-1][0] + text, script, upright)
    else:
        out.append((text, script, upright))


class Parser:
    def __init__(self, source: str):
        self.source = source
        self.i = 0

    def parse(self, stop: str | None = None) -> list[MathRun]:
        out: list[MathRun] = []
        while self.i < len(self.source):
            char = self.source[self.i]
            if stop and char == stop:
                self.i += 1
                return out
            if char == "}":
                raise LatexError("多余的右花括号")
            if char == "{":
                self.i += 1
                out.extend(self.parse("}"))
                continue
            if char == "&":
                self.i += 1
                _merge(out, "  ", upright=True)
                continue
            if char in "_^":
                self.i += 1
                script = "sub" if char == "_" else "sup"
                atom = self.atom()
                for text, _, upright in atom:
                    _merge(out, text, script, upright)
                continue
            if char == "\\":
                out.extend(self.command())
                continue
            self.i += 1
            if char == "\n":
                _merge(out, "  ", upright=True)
            else:
                _merge(out, char)
        if stop:
            raise LatexError(f"缺少 {stop}")
        return out

    def atom(self) -> list[MathRun]:
        while self.i < len(self.source) and self.source[self.i].isspace():
            self.i += 1
        if self.i >= len(self.source):
            raise LatexError("上下标或命令缺少参数")
        if self.source[self.i] == "{":
            self.i += 1
            return self.parse("}")
        if self.source[self.i] == "\\":
            return self.command()
        self.i += 1
        return [(self.source[self.i - 1], None, False)]

    def command(self) -> list[MathRun]:
        start = self.i
        if self.i < len(self.source) and self.source[self.i] == "\\":
            self.i += 1
        if self.i >= len(self.source):
            raise LatexError("公式末尾有多余反斜线")
        match = re.match(r"[A-Za-z]+", self.source[self.i:])
        if match:
            name = match.group(0)
            self.i += len(name)
        else:
            name = self.source[self.i]
            self.i += 1
        if name in {"left", "right", "displaystyle", "limits"}:
            return []
        if name in {"mathrm", "operatorname", "text", "mathbf", "boldsymbol", "mathbb", "mathcal", "mathsf"}:
            value = self.atom()
            return [(text, script, True) for text, script, _ in value]
        if name in {"frac", "dfrac", "tfrac"}:
            numerator = self.atom()
            denominator = self.atom()
            return [("(", None, False), *numerator, (")/(", None, False), *denominator, (")", None, False)]
        if name == "sqrt":
            value = self.atom()
            return [("√(", None, False), *value, (")", None, False)]
        if name == "binom":
            top = self.atom()
            bottom = self.atom()
            return [("C(", None, True), *top, (",", None, True), *bottom, (")", None, True)]
        if name == "xrightarrow":
            value = self.atom()
            return [("→", None, False), *[(text, "sup", upright) for text, _, upright in value]]
        if name in {"hat", "widehat", "dot", "bar", "overline", "vec"}:
            value = self.atom()
            mark = {"hat": "\u0302", "widehat": "\u0302", "dot": "\u0307", "bar": "\u0304", "overline": "\u0304", "vec": "\u20d7"}[name]
            if not value:
                raise LatexError(f"\\{name} 缺少参数")
            if name == "overline":
                return [("".join(char + mark if not char.isspace() else char for char in text), script, upright) for text, script, upright in value]
            text, script, upright = value[-1]
            value[-1] = (text + mark, script, upright)
            return value
        if name in {"bmod", "pmod"}:
            value = [] if name == "bmod" else self.atom()
            return [(" mod ", None, True), *value] if name == "bmod" else [(" (mod ", None, True), *value, (")", None, True)]
        if name == "not":
            value = self.atom()
            if not value:
                raise LatexError("\\not 缺少参数")
            text, script, upright = value[-1]
            value[-1] = (text + "\u0338", script, upright)
            return value
        if name in {"begin", "end"}:
            environment = "".join(text for text, _, _ in self.atom())
            if environment not in {"aligned", "cases"}:
                raise LatexError(f"不支持的公式环境：{environment}")
            return [("⎧", None, False)] if name == "begin" and environment == "cases" else []
        if name in {"min", "max", "ln", "log", "exp", "arg", "lim", "sup", "inf", "sin", "cos", "tan"}:
            return [(name, None, True)]
        if name in SYMBOLS:
            return [(SYMBOLS[name], None, False)]
        if name in SPACES:
            return [(SPACES[name], None, True)]
        if name in {"{", "}", "_", "^", "#", "$", "%", "&"}:
            return [(name, None, True)]
        if name == "!":
            return []
        raise LatexError(f"不支持的 LaTeX 命令（源位置 {start}）：\\{name}")


def latex_to_runs(source: str) -> list[MathRun]:
    runs = Parser(source.strip()).parse()
    if not any(text.strip() for text, _, _ in runs):
        raise LatexError("空公式")
    return runs


def latex_to_text(source: str) -> str:
    return "".join(text for text, _, _ in latex_to_runs(source))
