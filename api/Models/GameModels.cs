namespace Harfiyen.Api.Models;

public enum GamePhase
{
    Lobby,              // Oyuncular bekleniyor
    SelectingQuestion,  // Sıradaki oyuncu panodan harf/puan seçiyor
    TurnActive,         // Sıradaki oyuncunun 20 sn cevap süresi
    ButtonRace,         // Diğer oyuncular butona basma yarışında
    Answering,          // Butona basan oyuncu 10 sn içinde cevap veriyor
    LetterReveal,       // Kimse basmadı; harfler açılıyor
    QuestionResult,     // Soru bitti: Doğru cevap gösteriliyor (4 sn)
    RoundEnd,           // Tur bitti
    GameOver            // Oyun sona erdi
}

public sealed record BoardSlotDto(
    int SlotId,
    string Letter,
    int LetterCount,
    int Points,
    bool IsResolved);

public sealed record QuestionDto(
    int Index,          // 0-23
    string Definition,  // Tanım metni
    string[] Letters,   // Her harf: açıksa gerçek harf, kapalıysa boş string ("") veya boşluk (" ")
    int OpenCount,      // Şu an açık harf sayısı
    int TotalLetters);  // Toplam harf sayısı (boşluklar hariç)

public sealed record ScoreDto(Guid PlayerId, string PlayerName, int Score);

public sealed record QuestionResultDto(
    string FullAnswer,
    string? WinnerPlayerName,
    int EarnedPoints,
    bool IsCorrect);

public sealed record GameSnapshot(
    string RoomCode,
    GamePhase Phase,
    int Round,              // 1 veya 2
    int QuestionIndex,      // 0-23
    QuestionDto? Question,  // null ise panoda seçim bekleniyor
    Guid? ActivePlayerId,   // Sıradaki veya butona basan oyuncu
    int SecondsLeft,        // Kalan süre (UI için)
    IReadOnlyList<ScoreDto> Scores,
    IReadOnlyList<BoardSlotDto> Board, // 24 kutuluk pano
    QuestionResultDto? LastResult = null);
