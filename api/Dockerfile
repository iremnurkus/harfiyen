# Harfiyen API (.NET 11) - Render için.
# Derleme bağlamı depo köküdür (render.yaml: dockerContext: .), böylece havuz.jsonl yedek olarak imaja girer.
FROM mcr.microsoft.com/dotnet/sdk:11.0 AS build
WORKDIR /src
COPY api/Harfiyen.Api.csproj api/
RUN dotnet restore api/Harfiyen.Api.csproj
COPY api/ api/
RUN dotnet publish api/Harfiyen.Api.csproj -c Release -o /app --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:11.0 AS final
WORKDIR /app
COPY --from=build /app ./
# Supabase ayarlı değilse ya da ulaşılamazsa kullanılacak yedek soru havuzu
COPY havuz.jsonl ./havuz.jsonl
ENV ASPNETCORE_ENVIRONMENT=Production \
    PORT=10000
EXPOSE 10000
USER $APP_UID
ENTRYPOINT ["dotnet", "Harfiyen.Api.dll"]
