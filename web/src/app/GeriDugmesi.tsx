/** Mod seçme ekranına dönüş. Girişte logonun yanında, antrenmanda soru kartının solundaki boşlukta durur. */
export default function GeriDugmesi({ onGeri }: { onGeri: () => void }) {
  return (
    <button className="mod-geri" type="button" aria-label="Mod seçimine dön" onClick={onGeri}>
      <span aria-hidden="true">←</span> Geri
    </button>
  );
}
