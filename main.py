import glob
import json
import os
import sys
from dotenv import load_dotenv
from datetime import datetime, timedelta, timezone
from collections import defaultdict, Counter
import spotipy
from spotipy.oauth2 import SpotifyOAuth

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI")
ARQUIVO_BANCO = os.getenv("ARQUIVO_BANCO")
# ponytail: deslocamento fixo em horas (sem horário de verão); trocar por zoneinfo + tzdata se precisar de DST
FUSO_HORARIO = timezone(timedelta(hours=float(os.getenv("FUSO_HORARIO", "0"))))
MIN_MS_REPRODUCAO = 30_000  # Spotify só conta como reprodução a partir de 30s

sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
    client_id=CLIENT_ID,
    client_secret=CLIENT_SECRET,
    redirect_uri=REDIRECT_URI,
    scope="user-read-recently-played"
))

def carregar_historico():
    if os.path.exists(ARQUIVO_BANCO):
        with open(ARQUIVO_BANCO, "r", encoding="utf-8") as f:
            # Chave padronizada em segundos ("2026-11-28T13:08:16Z"): a API manda
            # milissegundos e o export não, assim a mesma faixa não entra duas vezes.
            return {k[:19] + "Z": v for k, v in json.load(f).items()}

    return {}

def salvar_historico(dados):
    with open(ARQUIVO_BANCO, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)

def atualizar_dados():
    historico = carregar_historico()
    resultado = sp.current_user_recently_played(limit=50)
    novas = 0

    for item in resultado["items"]:
        played_at = item["played_at"][:19] + "Z"
        track = item["track"]

        if played_at not in historico:
            historico[played_at] = {
                "musica": track["name"],
                "artista": track["artists"][0]["name"],
                "duracao_ms": track["duration_ms"]
            }
            novas += 1

    salvar_historico(historico)

    print(f"✅ Sincronização concluída: {novas} novas faixas salvas.\n")
    return historico

def importar_historico_antigo(pasta):
    """Importa os arquivos do "Baixar seus dados" do Spotify (histórico normal ou estendido)."""
    historico = carregar_historico()
    novas = 0

    for caminho in glob.glob(os.path.join(pasta, "**", "Streaming*History*.json"), recursive=True):
        if "Video" in os.path.basename(caminho):  # clipes ficam fora, só áudio
            continue

        with open(caminho, "r", encoding="utf-8") as f:
            registros = json.load(f)

        for r in registros:
            if "ts" in r:  # histórico estendido: Streaming_History_Audio_*.json
                data = r["ts"]
                musica = r.get("master_metadata_track_name")
                artista = r.get("master_metadata_album_artist_name")
                duracao = r.get("ms_played", 0)
            else:  # histórico de 1 ano: StreamingHistory_music_*.json
                data = r["endTime"].replace(" ", "T") + ":00Z"
                musica = r.get("trackName")
                artista = r.get("artistName")
                duracao = r.get("msPlayed", 0)

            if not musica:  # podcast/vídeo sem música
                continue

            # Sobrescreve o que veio da API: o export tem o tempo realmente ouvido
            novas += data not in historico
            historico[data] = {"musica": musica, "artista": artista, "duracao_ms": duracao}

    salvar_historico(historico)

    print(f"✅ Importação concluída: {novas} faixas antigas salvas.\n")
    return historico

def mostrar_maquina_do_tempo(historico):
    if not historico:
        print("Nenhum dado registrado ainda.")
        return

    tempo_por_mes = defaultdict(int)
    artistas_por_mes = defaultdict(Counter)
    faixas_por_mes = defaultdict(int)

    for data_iso, info in historico.items():
        # Converte a data UTC do Spotify para o fuso definido no .env
        dt = datetime.fromisoformat(data_iso.replace("Z", "+00:00")).astimezone(FUSO_HORARIO)
        chave_mes = dt.strftime("%Y-%m")  # Ex: "2026-12"

        # Minutos contam tudo; plays e artista só a partir de 30s, como no Spotify
        tempo_por_mes[chave_mes] += info["duracao_ms"]
        if info["duracao_ms"] >= MIN_MS_REPRODUCAO:
            artistas_por_mes[chave_mes][info["artista"]] += 1
            faixas_por_mes[chave_mes] += 1

    print("=" * 55)
    print("🕰️  SUA MÁQUINA DO TEMPO DO SPOTIFY")
    print("=" * 55)

    for mes in sorted(tempo_por_mes.keys(), reverse=True):
        total_minutos = tempo_por_mes[mes] / (1000 * 60)
        horas = int(total_minutos // 60)
        minutos = int(total_minutos % 60)
        # Mês só com faixas puladas não tem artista
        top_artista, qtd_plays = (artistas_por_mes[mes].most_common(1) or [("-", 0)])[0]

        print(f"📅 Mês: {mes}")
        print(f"   ⏱️  Tempo ouvido: {horas}h {minutos}min ({int(total_minutos)} min totais)")
        print(f"   🎵 Faixas tocadas: {faixas_por_mes[mes]}")
        print(f"   ⭐ Artista mais ouvido: {top_artista} ({qtd_plays}x)")
        print("-" * 55)

if __name__ == "__main__":
    # Uso: python main.py importar [pasta]   (padrão: data)
    if len(sys.argv) > 1 and sys.argv[1] == "importar":
        dados = importar_historico_antigo(sys.argv[2] if len(sys.argv) > 2 else "data")
    else:
        dados = atualizar_dados()
    mostrar_maquina_do_tempo(dados)