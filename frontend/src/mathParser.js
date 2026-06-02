
import katex from "katex";


const MATH_PATTERNS = [
  /\d+[a-zA-Z]\s*[\^√]/,       // 2x^2, 3√x
  /[a-zA-Z]\s*\^\s*\d+/,       // x^2, y^3
  /√\s*[\(a-zA-Z0-9]/,         // √5, √(x+1)
  /\d+\s*\/\s*\d+/,            // 3/4, 15/2
  /[a-zA-Z]\s*\/\s*[a-zA-Z0-9]/, // a/b, x/2
  /[∑∫π∞≠≤≥±°]/,                // спецсимволы
  /\$\$?[^$]+\$\$?/,            // $x^2$ — уже LaTeX
];

export function hasMathContent(text) {
  if (!text || text.length < 3) return false;
  return MATH_PATTERNS.some((p) => p.test(text));
}


const REPLACEMENTS = [
  // Степени: x^2, x^{abc}, 2x^3
  { pattern: /([a-zA-Z0-9])\^\{([^}]+)\}/g, replace: "$1^{$2}" },
  { pattern: /([a-zA-Z0-9])\^(\d+)/g, replace: "$1^{$2}" },
  { pattern: /([a-zA-Z0-9])\^([a-zA-Z0-9])/g, replace: "$1^{$2}" },

  // Корни: √x, √(x+1), √5
  { pattern: /√\(([^)]+)\)/g, replace: "\\sqrt{$1}" },
  { pattern: /√([a-zA-Z0-9]+)/g, replace: "\\sqrt{$1}" },

  // Дроби: a/b, (x+1)/(x-2)
  { pattern: /\(([^)]+)\)\s*\/\s*\(([^)]+)\)/g, replace: "\\frac{$1}{$2}" },
  { pattern: /(\d+)\s*\/\s*(\d+)/g, replace: "\\frac{$1}{$2}" },
  { pattern: /([a-zA-Z])\s*\/\s*([a-zA-Z0-9])/g, replace: "\\frac{$1}{$2}" },

  // Спецсимволы
  { pattern: /∑/g, replace: "\\sum " },
  { pattern: /∫/g, replace: "\\int " },
  { pattern: /π/g, replace: "\\pi " },
  { pattern: /∞/g, replace: "\\infty " },
  { pattern: /≠/g, replace: "\\neq " },
  { pattern: /≤/g, replace: "\\leq " },
  { pattern: /≥/g, replace: "\\geq " },
  { pattern: /±/g, replace: "\\pm " },
  { pattern: /°/g, replace: "^{\\circ}" },
];

export function textToLatex(text) {
  if (!text) return "";

  // Уже LaTeX — пропускаем
  if (/\$\$?/.test(text)) return text;

  let result = text;
  for (const { pattern, replace } of REPLACEMENTS) {
    result = result.replace(pattern, replace);
  }

  return result;
}


export function wrapMathInLatex(text) {
  if (!text || !hasMathContent(text)) return text;

  const latex = textToLatex(text);

  // Если после конвертации есть LaTeX-команды — оборачиваем
  if (/\\[a-zA-Z]+/.test(latex)) {
    // Не оборачиваем если уже есть $...$
    if (/\$/.test(text)) return latex;

    // Оборачиваем весь текст как формулу, если он короткий
    if (text.length < 100 && /[xXyYzZ]\^|√|∑|∫|π/.test(text)) {
      return `$${latex}$`;
    }

    // Для длинных текстов — оборачиваем только формульные части
    return latex;
  }

  return text;
}

export function renderLatex(text, options = {}) {
  if (!text) return "";

  const displayMode = options.displayMode ?? false;
  const throwOnError = false;

  // Уже HTML — пропускаем
  if (/<[a-z]+/.test(text)) return text;

  // Если есть $...$ — рендерим только их
  if (/\$/.test(text)) {
    return text
      .replace(/\$\$([\s\S]+?)\$\$/g, (_, formula) => {
        try {
          return katex.renderToString(formula.trim(), {
            displayMode: true,
            throwOnError,
          });
        } catch {
          return `$${formula}$`;
        }
      })
      .replace(/\$([^\$]+?)\$/g, (_, formula) => {
        try {
          return katex.renderToString(formula.trim(), {
            displayMode,
            throwOnError,
          });
        } catch {
          return `$${formula}$`;
        }
      });
  }

  // Нет $ — оборачиваем LaTeX-команды в $...$ и рендерим
  if (/\\[a-zA-Z]+/.test(text)) {
    return `$${text.trim()}$`
      .replace(/\$\$([\s\S]+?)\$\$/g, (_, formula) => {
        try {
          return katex.renderToString(formula.trim(), {
            displayMode: true,
            throwOnError,
          });
        } catch {
          return `$${formula}$`;
        }
      })
      .replace(/\$([^\$]+?)\$/g, (_, formula) => {
        try {
          return katex.renderToString(formula.trim(), {
            displayMode,
            throwOnError,
          });
        } catch {
          return `$${formula}$`;
        }
      });
  }

  return text;
}

export function detectMathHints(text) {
  if (!text) return [];

  const hints = [];
  const patterns = {
    Степени: /\^/,
    Корни: /√/,
    Дроби: /(?<!\\)\/(?!\\)/,
    Спецсимволы: /[∑∫π∞≠≤≥±°]/,
    LaTeX: /\$/,
  };

  for (const [name, pattern] of Object.entries(patterns)) {
    if (pattern.test(text)) {
      hints.push(name);
    }
  }

  return hints;
}
