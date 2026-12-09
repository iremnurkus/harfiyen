namespace Harfiyen.Api.Models;

public sealed record CreateRoomRequest(string PlayerName);

public sealed record JoinRoomRequest(string PlayerName);

public sealed record RoomMembership(
    string RoomCode,
    Guid PlayerId,
    string PlayerToken,
    RoomSnapshot Room);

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
    bool IsAdmin);
