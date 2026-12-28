/** Harf kutuları satıra sığmayan cevaplarda, hangi boşluklarda alt satıra geçileceğini bulur (kelimeler bölünmez). */
export function findLineBreaks(letters: string[], maxPerLine: number): Set<number> {
  const breaks = new Set<number>();
  let lineStart = 0;
  let lastSpace = -1;
  letters.forEach((letter, i) => {
    if (letter === " ") lastSpace = i;
    else if (i - lineStart >= maxPerLine && lastSpace >= lineStart) {
      breaks.add(lastSpace);
      lineStart = lastSpace + 1;
    }
  });
  return breaks;
}
