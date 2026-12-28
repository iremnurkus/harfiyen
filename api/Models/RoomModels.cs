namespace Harfiyen.Api.Models;

public sealed record CreateRoomRequest(string PlayerName, string? Character = null);

public sealed record JoinRoomRequest(string PlayerName, string? Character = null);

public sealed record RoomMembership(
    string RoomCode,
    Guid PlayerId,
    string PlayerToken,
    RoomSnapshot Room);

/// <summary>Bir oyuncu ayrıldıktan sonraki durum. Oda kapandıysa ya da değişmediyse Room ve Game null'dır.</summary>
public sealed record LeaveResult(
    string PlayerName,
    bool RoomClosed,
    RoomSnapshot? Room,
    GameSnapshot? Game);

public sealed record RoomSnapshot(
    string Code,
    int Capacity,
    IReadOnlyList<PlayerSnapshot> Players);

public sealed record PlayerSnapshot(
    Guid Id,
    string Name,
    int Seat,
    bool IsHost,
    bool IsReady,
    bool IsConnected,
    bool IsAdmin,
    string? Character = null); // "hayvan-baş-göz-boyun", örn. "4-1-0-2"
