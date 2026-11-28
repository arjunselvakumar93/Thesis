# Real-paper parser regression audit

Paper: `papers/1910.06709/zufallsvariablen.de.tex`.

No accidental AST-parser regression was found. The verified pre-cleanup backup and the current parser both reject 33 of 316 regions and return 4 subtraction review scopes. Commit `7421e5b` rejects 51 regions; none of the current failures parsed successfully there either.

| Check | Before investigation | After investigation |
|---|---:|---:|
| Unparsed math regions | 33/316 | 33/316 |
| Minus review scopes | 4 | 4 |
| Full test suite | 261 passing baseline | 261 passing |

Categories: A = confirmed accidental regression; B = pre-existing unsupported grammar; C = incomplete or ambiguous/unsafe syntax. Category B records a limitation already present in the previous parser, rather than claiming that each omission was a deliberate design decision.

Classification counts: A: 0; B: 20; C: 13.

## Ellipses

`\dots` is already configured with arity 0 and parses as a `Command`. `\ldots` parses through the existing generic fallback as a `SymbolAtom`, consuming only its control sequence. Both parse in addition expressions. `A_1,\dots,A_k` fails because top-level comma lists are unsupported, as does `A_1,A_k`; the error text names the remaining token after the comma. This is not loss of ellipsis-atom support.

## Scope of this investigation

No parser, matcher, configuration, tests, architecture, source paper, or saved decisions were changed. No legacy code was restored. Category B/C limitations remain unchanged. The older implementations were loaded only into temporary directories for comparison.

The actual review CLI was run with `--paper papers/1910.06709/zufallsvariablen.de.tex --preview`, entering `-`. It reported 33 unparsed regions and 4 review scopes. Preview output is in `evaluation/parser_regression_review_preview.txt`; the decision-file hash was unchanged.

## Required expression checks

- `a+b*c`: passed through `inspect_expression.py`.
- `P(A_1)+\dots+P(A_k)`: passed through `inspect_expression.py`.
- `x^{n+1}`: passed through `inspect_expression.py`.
- `a\cdot b`: passed through `inspect_expression.py`.
- `P(ωᵢ)`: passed through `inspect_expression.py`.
- `\foo{x}+y`: passed through `inspect_expression.py`.

## Every rejected region

### 1. Source line 75 ? category C

Exact extracted math source:

```tex
\omega=(2,2)\in\Omega
```

Current rejection: `Non-associative operators require explicit grouping`.

Why: The expression mixes chained relations at the configured binding level. Non-associative metadata rejects an unstated grouping; accepting it would require an explicit structural interpretation.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 2. Source line 139 ? category B

Exact extracted math source:

```tex
A_1,\dots,A_k\in\mathfrak{P}
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 3. Source line 158 ? category C

Exact extracted math source:

```tex
\Omega=\{
```

Current rejection: `Expected operand at offset 9`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 4. Source line 159 ? category C

Exact extracted math source:

```tex
\}
```

Current rejection: `Expected operand at offset 0`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 5. Source line 166 ? category C

Exact extracted math source:

```tex
P(
```

Current rejection: `Expected operand at offset 2`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 6. Source line 166 ? category C

Exact extracted math source:

```tex
)=1
```

Current rejection: `Expected operand at offset 0`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 7. Source line 167 ? category B

Exact extracted math source:

```tex
A_1,\dots,A_k\in\mathfrak{P}
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 8. Source line 176 ? category C

Exact extracted math source:

```tex
A_1=
```

Current rejection: `Expected operand at offset 4`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 9. Source line 176 ? category C

Exact extracted math source:

```tex
A_2=
```

Current rejection: `Expected operand at offset 4`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 10. Source line 198 ? category B

Exact extracted math source:

```tex
P(\omega_1), P(\omega_2), \dots, P(\omega_n)\geq 0
```

Current rejection: `Unsupported syntax at offset 13: 'P'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 11. Source line 202 ? category B

Exact extracted math source:

```tex
P(A):=\sum_{\omega_i\in A}P(\omega_i)
```

Current rejection: `Expected operand at offset 5`.

Why: The compound definition operator := is not configured as one operator. The configured : expects an operand, but encounters = instead. This was also rejected before simplification.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 12. Source line 217 ? category C

Exact extracted math source:

```tex

P(1)+ P(2)+ \cdots+ P(n) = P(1)+ 2\cdot P(1)+ \cdots+ n\cdot P(1) = 1\\
P(1)\cdot \sum_{i=1}^n = 1 \Leftrightarrow P(1) = \frac{2}{n(n+1)}

```

Current rejection: `Expected operand at offset 23`.

Why: The first display row parses. The second row contains a sum with lower/upper bounds followed immediately by =, with no summand/body; the parser cannot fabricate one.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 13. Source line 243 ? category C

Exact extracted math source:

```tex
A=
```

Current rejection: `Expected operand at offset 2`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 14. Source line 243 ? category C

Exact extracted math source:

```tex
B=
```

Current rejection: `Expected operand at offset 2`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 15. Source line 253 ? category B

Exact extracted math source:

```tex
A,B\subseteq\Omega
```

Current rejection: `Unsupported syntax at offset 2: 'B'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 16. Source line 254 ? category B

Exact extracted math source:

```tex
\omega_1,\ldots,\omega_n
```

Current rejection: `Unsupported syntax at offset 9: '\ldots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 17. Source line 289 ? category B

Exact extracted math source:

```tex

P(A\cup B)=P(A\setminus B)+P(B\setminus A)+P(A\cap B)\\
=\left(P(A\setminus B)+P(A\cap B)\right)+\left(P(B\setminus A)+P(A\cap B)\right)-P(A\cap B)\\
=P(A)+P(B)-P(A\cap B).

```

Current rejection: `Expected operand at offset 0`.

Why: A display continuation row starts with = and omits its left-hand side. The first row parses, but the existing alignment reader expects complete independent rows; it does not inherit an operand from the preceding row.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 18. Source line 304 ? category B

Exact extracted math source:

```tex
A,B\subseteq\Omega
```

Current rejection: `Unsupported syntax at offset 2: 'B'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 19. Source line 467 ? category B

Exact extracted math source:

```tex

\Omega_A=\{(i,j): i,j\in\{1,\dots,6\}, i\leq j\}\\
=\{(1,1),(1,2),\dots,(1,6),(2,2),\dots,(5,6),(6,6)\}.

```

Current rejection: `Expected operand at offset 0`.

Why: A display continuation row starts with = and omits its left-hand side. The first row parses, but the existing alignment reader expects complete independent rows; it does not inherit an operand from the preceding row.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 20. Source line 494 ? category B

Exact extracted math source:

```tex
\Omega_B=\{(i,j):i,j\in\{1,\dots,6\}\}\\
    =\{(1,1),(1,2),\dots,(1,6),(2,1),(2,2),\dots,(6,5),(6,6)\}.

```

Current rejection: `Expected operand at offset 0`.

Why: A display continuation row starts with = and omits its left-hand side. The first row parses, but the existing alignment reader expects complete independent rows; it does not inherit an operand from the preceding row.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 21. Source line 573 ? category B

Exact extracted math source:

```tex
x_1,\dots,x_n
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 22. Source line 575 ? category B

Exact extracted math source:

```tex

E(X):=\sum_{i=1}^n x_i\cdot P_X(x_i).

```

Current rejection: `Expected operand at offset 5`.

Why: The compound definition operator := is not configured as one operator. The configured : expects an operand, but encounters = instead. This was also rejected before simplification.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 23. Source line 621 ? category B

Exact extracted math source:

```tex
X_1,\dots,X_n
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 24. Source line 687 ? category B

Exact extracted math source:

```tex
x_1,\dots,x_n
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 25. Source line 689 ? category B

Exact extracted math source:

```tex

V(X)=E\left((X-E(X))^2\right)=\sum_{i=1}^n(x_i-E(X))^2\cdot P(\{X=x_i\})\\
=E(X^2)-(E(X))^2.

```

Current rejection: `Expected operand at offset 0`.

Why: A display continuation row starts with = and omits its left-hand side. The first row parses, but the existing alignment reader expects complete independent rows; it does not inherit an operand from the preceding row.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 26. Source line 733 ? category B

Exact extracted math source:

```tex
a,b
```

Current rejection: `Unsupported syntax at offset 2: 'b'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 27. Source line 752 ? category B

Exact extracted math source:

```tex
i=1,\dots,n
```

Current rejection: `Unsupported syntax at offset 4: '\dots'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 28. Source line 757 ? category B

Exact extracted math source:

```tex
x_1 \in X_1(\Omega), x_2 \in X_2(\Omega), \dots, x_n \in
X_n(\Omega)
```

Current rejection: `Unsupported syntax at offset 21: 'x'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 29. Source line 769 ? category B

Exact extracted math source:

```tex
\Omega=\{(r,g,b): r\in\{1,2,3,4\}, g\in\{1,2,3,4,5,6\},
b\in\{1,2,3,4,5,6,7,8\}\}
```

Current rejection: `Non-associative operators require explicit grouping`.

Why: The configured colon and membership relation share a binding level; this multi-clause set-builder form lacks a supported grouping interpretation in the existing grammar and triggers the non-associative guard. It was also rejected before simplification.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 30. Source line 779 ? category C

Exact extracted math source:

```tex
X=
```

Current rejection: `Expected operand at offset 2`.

Why: The source splits mathematical notation across separate dollar-delimited regions and ordinary prose. This individual region has a missing operand or an unmatched group; combining it with another region would cross a math boundary and invent scope.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 31. Source line 780 ? category C

Exact extracted math source:

```tex
x=r+g+b\in\{3,4,\dots,18\}
```

Current rejection: `Non-associative operators require explicit grouping`.

Why: The expression mixes chained relations at the configured binding level. Non-associative metadata rejects an unstated grouping; accepting it would require an explicit structural interpretation.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 32. Source line 798 ? category C

Exact extracted math source:

```tex
P(\{X=A\} \cap \{Y=\overline{A}\})=P(\emptyset)=0\neq P_X(A)\cdot P_Y(\overline{A})
```

Current rejection: `Non-associative operators require explicit grouping`.

Why: The expression mixes chained relations at the configured binding level. Non-associative metadata rejects an unstated grouping; accepting it would require an explicit structural interpretation.

Worked before simplification: **No**. Both compared versions reject this same source region.

### 33. Source line 868 ? category B

Exact extracted math source:

```tex
X_A, Y_A, X_B, Y_B
```

Current rejection: `Unsupported syntax at offset 5: 'Y'`.

Why: A top-level comma-separated list is outside the existing grammar. The comma is consumed as trailing punctuation; the next item is then reported as unsupported. Ellipsis and ordinary/function tokens work as operands in supported contexts.

Worked before simplification: **No**. Both compared versions reject this same source region.
