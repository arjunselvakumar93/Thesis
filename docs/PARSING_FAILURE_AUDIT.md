# Mathematical parsing failure audit

Target: `papers/1910.06709/zufallsvariablen.de.tex` with the default expression configuration.

Baseline: 316 extracted regions; 283 parsed (89.6%); 0 partially preserved environments; 33 failures. 97 parsed regions contain generic symbol/command fallbacks. Fallback preservation is not semantic recognition.

Offsets are zero-based Python character offsets into the original UTF-8-decoded document; end offsets are exclusive. Lines are one-based. Source blocks below preserve the exact extracted content, including leading/trailing whitespace. Reported baseline token positions may be misleading for alignment rows and non-associative chains; corrected diagnostics are recorded in the outcome section.

| Category | Regions | Cause | Minimal action |
|---|---:|---|---|
| Top-level comma lists | 13 | Commas are consumed only as trailing punctuation at the top level; the next token is blamed. | Parse neutral comma-separated MathSequence nodes; do not distribute relations across list items. |
| Composite operator configuration | 2 | `:=` is tokenized as two separately registered operators. | Register the composite token in configuration; assign no semantic macro. |
| Mixed relation/colon chains | 4 | Equal-precedence non-associative operators conflict with equality or colon. | Preserve rejection and correct the error location; require explicit grammar policy or grouping. |
| Leading-relation display continuation | 4 | Each alignment row is parsed independently; a row beginning with `=` has no local left operand. | Correct row-to-region diagnostic offsets; defer structural continuation recovery. |
| Incomplete standalone fragments / missing body | 10 | Nine math fragments span prose; one sum is missing its body. | Preserve rejection; never join across text or invent an operand. |

## Architecture and interpretation

- Generic alphabetic control sequences become SymbolAtom or OpaqueCommandApplication. That fallback supplies a primary expression, not a missing list separator, operator fixity, or missing operand. Configured commands and bound constructs take priority and enforce their argument/body requirements.
- Ordinary letters are valid atom tokens. The reported letters follow unconsumed list separators; they are not unsupported symbols.
- Parenthesized/braced lists already have generic comma handling. No existing top-level option enables the same syntax.
- The registry already supports multi-character operator tokens and longest-first tokenization, so `:=` needs configuration rather than special parser code.
- Prefix/bound operators, aliases, command arguments, and function callability are configurable. They do not establish the meaning of arbitrary commands such as unconfigured relation spellings.
- The four mixed chains include equality/membership, colon/membership in a set-builder form, and equality/inequality. Changing precedence or associativity would choose a grouping; that needs an explicit syntax policy.
- Both structural and semantic occurrence discovery skip regions with no AST. Thus a single failure can exclude otherwise meaningful subexpressions in that entire region. This is conservative annotation behavior, but diagnostics must make the exclusion visible.
- The old CLI reports file and absolute region offset when review runs, but no source snippet or useful line/column. Its dedicated unsupported report has region lines/source; alignment errors incorrectly use row-local positions, and mixed-chain errors can point after the conflicting operator. Default CLI startup does not always run diagnostics.
- Coverage measures successful parsing of extracted math regions, not TeX compilation, mathematical truth, semantic correctness, or annotation readiness. The extractor does not expand macros or join math fragments across prose. Generic fallbacks can increase coverage without supplying meaning. Existing opaque environment preservation must be counted separately from complete parsing.

## Every original failure

### Region 21, document line 75

Document span: `[3360:3381]`. Baseline error: `Non-associative operators require explicit grouping`.

Reported token: `\Omega`; reported region offset: `15`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
\omega=(2,2)\in\Omega
```

Reported-token context (JSON-escaped):

```json
"\\omega=(2,2)\\in\\Omega"
```

### Region 36, document line 139

Document span: `[6099:6127]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
A_1,\dots,A_k\in\mathfrak{P}
```

Reported-token context (JSON-escaped):

```json
"A_1,\\dots,A_k\\in\\mathfrak{P}"
```

### Region 43, document line 158

Document span: `[6958:6967]`. Baseline error: `Expected operand at offset 9`.

Reported token: `<end>`; reported region offset: `9`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
\Omega=\{
```

Reported-token context (JSON-escaped):

```json
"\\Omega=\\{"
```

### Region 44, document line 159

Document span: `[7066:7068]`. Baseline error: `Expected operand at offset 0`.

Reported token: `\}`; reported region offset: `0`; diagnostic category: `delimiter_or_group`.

Exact region:

```latex
\}
```

Reported-token context (JSON-escaped):

```json
"\\}"
```

### Region 47, document line 166

Document span: `[7479:7481]`. Baseline error: `Expected operand at offset 2`.

Reported token: `<end>`; reported region offset: `2`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
P(
```

Reported-token context (JSON-escaped):

```json
"P("
```

### Region 48, document line 166

Document span: `[7499:7502]`. Baseline error: `Expected operand at offset 0`.

Reported token: `)`; reported region offset: `0`; diagnostic category: `delimiter_or_group`.

Exact region:

```latex
)=1
```

Reported-token context (JSON-escaped):

```json
")=1"
```

### Region 49, document line 167

Document span: `[7548:7576]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
A_1,\dots,A_k\in\mathfrak{P}
```

Reported-token context (JSON-escaped):

```json
"A_1,\\dots,A_k\\in\\mathfrak{P}"
```

### Region 51, document line 176

Document span: `[7939:7943]`. Baseline error: `Expected operand at offset 4`.

Reported token: `<end>`; reported region offset: `4`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
A_1=
```

Reported-token context (JSON-escaped):

```json
"A_1="
```

### Region 52, document line 176

Document span: `[7966:7970]`. Baseline error: `Expected operand at offset 4`.

Reported token: `<end>`; reported region offset: `4`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
A_2=
```

Reported-token context (JSON-escaped):

```json
"A_2="
```

### Region 57, document line 198

Document span: `[8826:8876]`. Baseline error: `Unsupported syntax at offset 13: 'P'`.

Reported token: `P`; reported region offset: `13`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
P(\omega_1), P(\omega_2), \dots, P(\omega_n)\geq 0
```

Reported-token context (JSON-escaped):

```json
"P(\\omega_1), P(\\omega_2), \\dots, P(\\omega_n"
```

### Region 61, document line 202

Document span: `[9146:9183]`. Baseline error: `Expected operand at offset 5`.

Reported token: `=`; reported region offset: `5`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
P(A):=\sum_{\omega_i\in A}P(\omega_i)
```

Reported-token context (JSON-escaped):

```json
"P(A):=\\sum_{\\omega_i\\in A}P(\\omega_"
```

### Region 67, document line 217

Document span: `[10007:10147]`. Baseline error: `Expected operand at offset 23`.

Reported token: `=`; reported region offset: `23`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex

P(1)+ P(2)+ \cdots+ P(n) = P(1)+ 2\cdot P(1)+ \cdots+ n\cdot P(1) = 1\\
P(1)\cdot \sum_{i=1}^n = 1 \Leftrightarrow P(1) = \frac{2}{n(n+1)}

```

Reported-token context (JSON-escaped):

```json
"P(1)+ P(2)+ \\cdots+ P(n) = P(1)+ 2\\cdot P(1)+ \\cdots"
```

### Region 72, document line 243

Document span: `[11503:11505]`. Baseline error: `Expected operand at offset 2`.

Reported token: `<end>`; reported region offset: `2`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
A=
```

Reported-token context (JSON-escaped):

```json
"A="
```

### Region 73, document line 243

Document span: `[11528:11530]`. Baseline error: `Expected operand at offset 2`.

Reported token: `<end>`; reported region offset: `2`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
B=
```

Reported-token context (JSON-escaped):

```json
"B="
```

### Region 76, document line 253

Document span: `[11997:12015]`. Baseline error: `Unsupported syntax at offset 2: 'B'`.

Reported token: `B`; reported region offset: `2`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
A,B\subseteq\Omega
```

Reported-token context (JSON-escaped):

```json
"A,B\\subseteq\\Omega"
```

### Region 77, document line 254

Document span: `[12029:12053]`. Baseline error: `Unsupported syntax at offset 9: '\\ldots'`.

Reported token: `\ldots`; reported region offset: `9`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
\omega_1,\ldots,\omega_n
```

Reported-token context (JSON-escaped):

```json
"\\omega_1,\\ldots,\\omega_n"
```

### Region 100, document line 289

Document span: `[13504:13678]`. Baseline error: `Expected operand at offset 0`.

Reported token: `=`; reported region offset: `0`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex

P(A\cup B)=P(A\setminus B)+P(B\setminus A)+P(A\cap B)\\
=\left(P(A\setminus B)+P(A\cap B)\right)+\left(P(B\setminus A)+P(A\cap B)\right)-P(A\cap B)\\
=P(A)+P(B)-P(A\cap B).

```

Reported-token context (JSON-escaped):

```json
"\nP(A\\cup B)=P(A\\setminus B)+P("
```

### Region 102, document line 304

Document span: `[14255:14273]`. Baseline error: `Unsupported syntax at offset 2: 'B'`.

Reported token: `B`; reported region offset: `2`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
A,B\subseteq\Omega
```

Reported-token context (JSON-escaped):

```json
"A,B\\subseteq\\Omega"
```

### Region 174, document line 467

Document span: `[23019:23125]`. Baseline error: `Expected operand at offset 0`.

Reported token: `=`; reported region offset: `0`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex

\Omega_A=\{(i,j): i,j\in\{1,\dots,6\}, i\leq j\}\\
=\{(1,1),(1,2),\dots,(1,6),(2,2),\dots,(5,6),(6,6)\}.

```

Reported-token context (JSON-escaped):

```json
"\n\\Omega_A=\\{(i,j): i,j\\in\\{1,\\"
```

### Region 193, document line 494

Document span: `[24326:24431]`. Baseline error: `Expected operand at offset 0`.

Reported token: `=`; reported region offset: `0`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
\Omega_B=\{(i,j):i,j\in\{1,\dots,6\}\}\\
    =\{(1,1),(1,2),\dots,(1,6),(2,1),(2,2),\dots,(6,5),(6,6)\}.

```

Reported-token context (JSON-escaped):

```json
"\\Omega_B=\\{(i,j):i,j\\in\\{1,\\do"
```

### Region 229, document line 573

Document span: `[28566:28579]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
x_1,\dots,x_n
```

Reported-token context (JSON-escaped):

```json
"x_1,\\dots,x_n"
```

### Region 231, document line 575

Document span: `[28651:28690]`. Baseline error: `Expected operand at offset 5`.

Reported token: `=`; reported region offset: `5`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex

E(X):=\sum_{i=1}^n x_i\cdot P_X(x_i).

```

Reported-token context (JSON-escaped):

```json
"\nE(X):=\\sum_{i=1}^n x_i\\cdot P_X(x_"
```

### Region 243, document line 621

Document span: `[31026:31039]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
X_1,\dots,X_n
```

Reported-token context (JSON-escaped):

```json
"X_1,\\dots,X_n"
```

### Region 258, document line 687

Document span: `[34820:34833]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
x_1,\dots,x_n
```

Reported-token context (JSON-escaped):

```json
"x_1,\\dots,x_n"
```

### Region 260, document line 689

Document span: `[34892:34986]`. Baseline error: `Expected operand at offset 0`.

Reported token: `=`; reported region offset: `0`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex

V(X)=E\left((X-E(X))^2\right)=\sum_{i=1}^n(x_i-E(X))^2\cdot P(\{X=x_i\})\\
=E(X^2)-(E(X))^2.

```

Reported-token context (JSON-escaped):

```json
"\nV(X)=E\\left((X-E(X))^2\\right)"
```

### Region 273, document line 733

Document span: `[37187:37190]`. Baseline error: `Unsupported syntax at offset 2: 'b'`.

Reported token: `b`; reported region offset: `2`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
a,b
```

Reported-token context (JSON-escaped):

```json
"a,b"
```

### Region 280, document line 752

Document span: `[37984:37995]`. Baseline error: `Unsupported syntax at offset 4: '\\dots'`.

Reported token: `\dots`; reported region offset: `4`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
i=1,\dots,n
```

Reported-token context (JSON-escaped):

```json
"i=1,\\dots,n"
```

### Region 284, document line 757

Document span: `[38355:38423]`. Baseline error: `Unsupported syntax at offset 21: 'x'`.

Reported token: `x`; reported region offset: `21`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
x_1 \in X_1(\Omega), x_2 \in X_2(\Omega), \dots, x_n \in
X_n(\Omega)
```

Reported-token context (JSON-escaped):

```json
"x_1 \\in X_1(\\Omega), x_2 \\in X_2(\\Omega), \\dots, x_"
```

### Region 285, document line 769

Document span: `[38917:38998]`. Baseline error: `Non-associative operators require explicit grouping`.

Reported token: `,`; reported region offset: `33`; diagnostic category: `expression_list`.

Exact region:

```latex
\Omega=\{(r,g,b): r\in\{1,2,3,4\}, g\in\{1,2,3,4,5,6\},
b\in\{1,2,3,4,5,6,7,8\}\}
```

Reported-token context (JSON-escaped):

```json
",g,b): r\\in\\{1,2,3,4\\}, g\\in\\{1,2,3,4,5,6\\},\nb\\in\\{1"
```

### Region 294, document line 779

Document span: `[39559:39561]`. Baseline error: `Expected operand at offset 2`.

Reported token: `<end>`; reported region offset: `2`; diagnostic category: `incomplete_expression`.

Exact region:

```latex
X=
```

Reported-token context (JSON-escaped):

```json
"X="
```

### Region 295, document line 780

Document span: `[39595:39621]`. Baseline error: `Non-associative operators require explicit grouping`.

Reported token: `\{`; reported region offset: `10`; diagnostic category: `delimiter_or_group`.

Exact region:

```latex
x=r+g+b\in\{3,4,\dots,18\}
```

Reported-token context (JSON-escaped):

```json
"x=r+g+b\\in\\{3,4,\\dots,18\\}"
```

### Region 297, document line 798

Document span: `[40463:40546]`. Baseline error: `Non-associative operators require explicit grouping`.

Reported token: `P`; reported region offset: `54`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
P(\{X=A\} \cap \{Y=\overline{A}\})=P(\emptyset)=0\neq P_X(A)\cdot P_Y(\overline{A})
```

Reported-token context (JSON-escaped):

```json
"})=P(\\emptyset)=0\\neq P_X(A)\\cdot P_Y(\\overline{A})"
```

### Region 316, document line 868

Document span: `[44946:44964]`. Baseline error: `Unsupported syntax at offset 5: 'Y'`.

Reported token: `Y`; reported region offset: `5`; diagnostic category: `unsupported_syntax`.

Exact region:

```latex
X_A, Y_A, X_B, Y_B
```

Reported-token context (JSON-escaped):

```json
"X_A, Y_A, X_B, Y_B"
```

## Confirmed fixes and final outcome

Final measurement: 316 regions; 298 fully parsed; 0 partially preserved; 18 failed; 94.3% AST coverage. 103 regions contain generic symbol/command fallbacks.

The 15 newly parsed regions are complete structural parses, not error recovery. Comma lists use the existing MathSequence container with item roles; relations are not distributed over earlier list items. Composite operator recognition is supplied by configuration. No semantic macros or SMGloM candidates were added.

| Category | Before failures | After failures | Fix / remaining limitation |
|---|---:|---:|---|
| Top-level comma lists | 13 | 0 | Shared comma-list grammar; neutral ordered items, no implied universal quantification or distributed relation. |
| Composite operator configuration | 2 | 0 | Explicit `:=` registry entry; no semantic interpretation. |
| Mixed relation/colon chains | 4 | 4 | Conflicting operator now located correctly; conservative rejection retained. Explicit structural policy is still required. |
| Leading-relation display continuation | 4 | 4 | Row-to-region diagnostic rebasing fixed; no inferred left operand or automatic row joining. |
| Incomplete fragments / missing sum body | 10 | 10 | Rejected: nine fragments span prose; the sum lacks a body. No cross-text joining or fabricated operands. |

### Responsible rules and corrected token locations

For repaired lists the causative token is the top-level comma, rather than the following symbol blamed by the old diagnostic. The operator `:=` is shown as a composite token rather than the second half blamed previously. Other positions below are current region-relative diagnostics.

| Original region | Responsible rule / category | Causative token and region offset | Current state |
|---|---|---|---|
| 21 | `_expression / non-associative same-precedence conflict` | `\in` at `12` | Failed; no AST, excluded from review and annotation |
| 36 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 43 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `9` | Failed; no AST, excluded from review and annotation |
| 44 | `_primary / incomplete or unmatched standalone math fragment` | `\}` at `0` | Failed; no AST, excluded from review and annotation |
| 47 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `2` | Failed; no AST, excluded from review and annotation |
| 48 | `_primary / incomplete or unmatched standalone math fragment` | `)` at `0` | Failed; no AST, excluded from review and annotation |
| 49 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 51 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `4` | Failed; no AST, excluded from review and annotation |
| 52 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `4` | Failed; no AST, excluded from review and annotation |
| 57 | `parse / top-level comma list` | `,` at `11` | Parsed; exact original source preserved |
| 61 | `Registry longest-token lookup / missing composite operator` | `:=` at `4` | Parsed; exact original source preserved |
| 67 | `_bound_construct -> _primary / missing body` | `=` at `96` | Failed; no AST, excluded from review and annotation |
| 72 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `2` | Failed; no AST, excluded from review and annotation |
| 73 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `2` | Failed; no AST, excluded from review and annotation |
| 76 | `parse / top-level comma list` | `,` at `1` | Parsed; exact original source preserved |
| 77 | `parse / top-level comma list` | `,` at `8` | Parsed; exact original source preserved |
| 100 | `_parse_alignment -> _primary / leading infix continuation` | `=` at `57` | Failed; no AST, excluded from review and annotation |
| 102 | `parse / top-level comma list` | `,` at `1` | Parsed; exact original source preserved |
| 174 | `_parse_alignment -> _primary / leading infix continuation` | `=` at `52` | Failed; no AST, excluded from review and annotation |
| 193 | `_parse_alignment -> _primary / leading infix continuation` | `=` at `45` | Failed; no AST, excluded from review and annotation |
| 229 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 231 | `Registry longest-token lookup / missing composite operator` | `:=` at `5` | Parsed; exact original source preserved |
| 243 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 258 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 260 | `_parse_alignment -> _primary / leading infix continuation` | `=` at `76` | Failed; no AST, excluded from review and annotation |
| 273 | `parse / top-level comma list` | `,` at `1` | Parsed; exact original source preserved |
| 280 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |
| 284 | `parse / top-level comma list` | `,` at `19` | Parsed; exact original source preserved |
| 285 | `_expression / non-associative same-precedence conflict` | `\in` at `19` | Failed; no AST, excluded from review and annotation |
| 294 | `_primary / incomplete or unmatched standalone math fragment` | `<end>` at `2` | Failed; no AST, excluded from review and annotation |
| 295 | `_expression / non-associative same-precedence conflict` | `\in` at `7` | Failed; no AST, excluded from review and annotation |
| 297 | `_expression / non-associative same-precedence conflict` | `\neq` at `49` | Failed; no AST, excluded from review and annotation |
| 316 | `parse / top-level comma list` | `,` at `3` | Parsed; exact original source preserved |

### Surrounding prose for incomplete math fragments

These boundaries are valid LaTeX document layout but do not enclose complete mathematical expressions. The extractor must not silently combine them across prose.

Region 43:

```json
"Flächeninhalt von $1$\nhat.\\\\\n\nSei $\\Omega=\\{$oben-links, oben, oben-rechts, mitte-links, mitte,\nmitte-rechts,"
```

Region 44:

```json
", unten-links, unten, unten-rechts$\\}$ die \\sr{set}{Menge} der neun\nPuzzleteile und $\\mathfrak{P}(\\Ome"
```

Region 47:

```json
"v}:\n\\begin{enumerate}[(P1)]\n\\item $P($alle Puzzleteile$)=1$.\n\\item Sind die Auswahlen von Puzzleteilen"
```

Region 48:

```json
"}[(P1)]\n\\item $P($alle Puzzleteile$)=1$.\n\\item Sind die Auswahlen von Puzzleteilen $A_1,\\dots,A_k\\in\\ma"
```

Region 51:

```json
"ns einmal vorkommt. Die Auswahlen\n$A_1=$(Alle Randteile) und $A_2=$(Alle Teile außer den unteren) wären "
```

Region 52:

```json
"wahlen\n$A_1=$(Alle Randteile) und $A_2=$(Alle Teile außer den unteren) wären zum Beispiel nicht\n\\sr{disj"
```

Region 72:

```json
"tem Für die disjunkten Ereignisse $A=$(Wurf kleiner 3) und $B=$(Wurf größer 3) prüfen Sie explizit nac"
```

Region 73:

```json
"eignisse $A=$(Wurf kleiner 3) und $B=$(Wurf größer 3) prüfen Sie explizit nach, ob $P(A\\cup B)=P(A)+P("
```

Region 294:

```json
"riable}{Zufallsvariablen} $R$ und $X=$(Summe der drei\nAugenwerte) mit $x=r+g+b\\in\\{3,4,\\dots,18\\}$, wi"
```

### Remaining safety and metric limits

- The four continuation displays and the incomplete-sum display are kept as failures, even though some rows are independently parseable. Recovering verified rows would require an explicit recovery state and eligibility checks; no new partial-recovery path was introduced.
- Existing OpaqueEnvironmentBody preservation is now counted as partially preserved rather than fully parsed. The legacy parsed/coverage fields remain AST-presence metrics for compatibility. Fully parsed counts still include generic unknown-command fallbacks, which supply no semantic meanings.
- Unknown relation-like commands can remain primary symbols in juxtaposition. A successful AST therefore does not prove that all intended operator fixities or scopes are recognized. Function-like notation remains dependent on callable metadata.
- Review preflight for `--paper` now reports failed regions before notation selection. Failure messages contain exact document line/column, region span, failing token, nearby source, and an explicit exclusion/recovery notice. The full diagnostic command retains complete region source.
- Parser source strings, document strings, and every AST/source span remain unchanged. Successful list-item annotation is independently matched and validated; failed regions have no annotation scopes.

Reproduce:

```powershell
py -3.10 src/review_workflow.py --paper "papers/1910.06709/zufallsvariablen.de.tex" --report-unsupported
py -3.10 src/parser_diagnostics.py --papers "papers/1910.06709/zufallsvariablen.de.tex" --json
py -3.10 -m unittest discover -s tests
```

Validation: the final full suite passed all 294 tests in 44.830 seconds (286 existing tests plus eight focused regressions), with zero failures. Tests cover neutral list structure and exact spans, unknown-command fallbacks, malformed lists/fragments and missing bodies, generic configured composite operators, mixed-chain diagnostics, alignment error rebasing, opaque-versus-full coverage, CLI preflight diagnostics, and safe annotation of complete list items while failed regions remain excluded.
