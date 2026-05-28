# Prompt: Criar flint-py — Port Python do Flint

Este documento é um prompt de sessão para criar o repositório `flint-py` a partir do zero.
Execute-o em um novo diretório vazio (`~/git/flint-py/`) com Claude Code ou equivalente.

---

## Contexto

Criar um novo repositório Python chamado `flint-py` que espelha a arquitetura do projeto
`flint` (C/LVGL), disponível em `~/git/flint/`. O `flint` original permanece intacto como
referência — não modificar nada nele.

Leia estes arquivos antes de qualquer decisão:

**Referência — arquitetura atual (C):**
- `~/git/flint/docs/FLINT_SPEC.md` — especificação completa
- `~/git/flint/docs/architecture.md` — modelo de threading, HAL, camadas
- `~/git/flint/src/hal/hal.h` — interface HAL completa
- `~/git/flint/src/core/tool.h` — contrato de tool (macro `FLINT_REGISTER_TOOL`)
- `~/git/flint/src/core/registry.c` — descoberta via linker section
- `~/git/flint/src/main.c` — entry points: `app_main`, `app_event`
- `~/git/flint/src/shell/shell.c` — máquina de estados: menu ↔ tool
- `~/git/flint/src/web/web_server.c` — HTTP+WebSocket, rotas da API
- `~/git/flint/src/web/index.html` — frontend existente (reusar)
- `~/git/flint/tools/dummy/dummy.c` — tool de referência (contrato mínimo)
- `~/git/flint/tools/wifi/wifi_scan.c` — tool real com threading
- `~/git/flint/tools/wifi/wifi_deauth.c` — tool real com subprocess
- `~/git/flint/CLAUDE.md` — guia de contribuição

**Referência — display/input no CardputerZero (Python já resolvido):**
- `~/git/Raspyjack/LCD_Config.py` — framebuffer `/dev/fb0` vs SPI HAL
- `~/git/Raspyjack/LCD_1in44.py` — driver de display unificado
- `~/git/Raspyjack/gpio_shim.py` — drop-in RPi.GPIO via evdev
- `~/git/Raspyjack/evdev_keys.py` — TCA8418 via `/dev/input/eventX`
- `~/git/Raspyjack/rj_input.py` — input virtual via WebSocket
- `~/git/Raspyjack/payloads/_display_helper.py` — ScaledDraw
- `~/git/Raspyjack/device_server.py` — screen cast + WebSocket

---

## Decisão arquitetural

Criar `flint-py` como repositório Python independente que:

- Espelha a mesma estrutura de camadas do flint C
- Roda no CardputerZero via APPLaunch (não substitui o launcher)
- Roda no RPi 3B identicamente (mesmo SoC BCM2837, sem HAL separado)
- Tem emulador de desenvolvimento que funciona no desktop sem hardware
- Prepara terreno para Flipper One (256×144, FlipCTL TBD) via abstração de display
- **Sem submódulos git, sem vendor/**, sem dependências de compilação além do pip

---

## Targets

### 1. CardputerZero + RPi 3B (mesmo código, mesmo HAL)

- Display: PIL → RGB565 → mmap `/dev/fb0` (padrão Raspyjack `LCD_Config.py`)
- Input: evdev TCA8418 em `/dev/input/eventX` (padrão Raspyjack `evdev_keys.py`)
- Launcher: APPLaunch via `.desktop` file
- `FLINT_TARGET=cardputer` (default no device)

### 2. Emulador desktop (substitui czdev para Python)

- Display: PIL → pygame window 640×340 (2× scale para visibilidade)
- Input: teclado do desktop mapeado para as teclas do CardputerZero
- Launcher: execução direta (`python -m flint`)
- `FLINT_TARGET=emulator` (ou `FLINT_MOCK_HAL=1` implica emulator)
- Sem hardware necessário, roda em qualquer Linux/macOS

### 3. Flipper One (futuro — preparar, não implementar)

- Display: 256×144 px (diferente do CardputerZero)
- Launcher: FlipCTL (API não pública ainda)
- `FLINT_TARGET=flipperone` — reservado, levanta `NotImplementedError`
- A abstração de display **deve** suportar resolução configurável desde o início

---

## Estrutura de diretórios

```
flint-py/
├── flint/
│   ├── __init__.py
│   ├── main.py                   # entry point (equivalente a src/main.c)
│   ├── core/
│   │   ├── registry.py           # descoberta de tools via importlib
│   │   ├── tool.py               # classe base FlintTool + decorador @flint_tool
│   │   └── context.py            # FlintContext (equivalente a flint_ctx_t)
│   ├── hal/
│   │   ├── base.py               # interface abstrata HAL (ABCs)
│   │   ├── mock/                 # HAL mock completo (dados simulados realistas)
│   │   │   ├── wifi.py
│   │   │   ├── bt.py
│   │   │   ├── ir.py
│   │   │   ├── storage.py        # SQLite real (~/.flint/storage.db)
│   │   │   └── sys_.py
│   │   └── real/                 # HAL real (cardputer/rpi3b)
│   │       ├── wifi.py           # scapy + subprocess(aircrack-ng)
│   │       ├── bt.py             # bleak
│   │       ├── ir.py
│   │       ├── storage.py        # SQLite real
│   │       └── sys_.py           # subprocess(argv[]) sem shell injection
│   ├── display/
│   │   ├── base.py               # interface abstrata Display
│   │   ├── framebuffer.py        # /dev/fb0 (cardputer/rpi3b)
│   │   ├── pygame_display.py     # pygame window (emulador)
│   │   └── config.py             # resolução por target, ScaledDraw
│   ├── input/
│   │   ├── base.py               # interface abstrata Input
│   │   ├── evdev_input.py        # TCA8418 (cardputer/rpi3b)
│   │   ├── keyboard_input.py     # teclado desktop (emulador)
│   │   └── remote_input.py       # WebSocket (todos os targets)
│   ├── shell/
│   │   ├── shell.py              # máquina de estados menu ↔ tool
│   │   ├── menu.py               # tela de menu (categoria → tool)
│   │   └── tool_screen.py        # tela de tool ativa
│   ├── web/
│   │   ├── server.py             # asyncio + websockets (porta 8080)
│   │   ├── screen_cast.py        # PIL Image → JPEG → broadcast
│   │   └── index.html            # frontend existente (copiar de ~/git/flint/src/web/)
│   └── config.py                 # FLINT_TARGET, FLINT_MOCK_HAL, resolução
├── tools/
│   ├── __init__.py
│   ├── dummy/
│   │   └── dummy.py              # tool de referência (porta de dummy.c)
│   ├── wifi/
│   │   ├── wifi_scan.py          # porta de wifi_scan.c
│   │   └── wifi_deauth.py        # porta de wifi_deauth.c
│   └── system/
│       └── web_server_tool.py    # porta de web_server_tool.c
├── tests/
│   ├── test_registry.py          # descoberta + contrato de todas as tools
│   ├── test_hal_mock.py
│   ├── test_shell.py
│   ├── test_web.py
│   └── conftest.py               # fixtures: mock HAL, mock display
├── docs/
│   ├── prerequisites.md          # pré-requisitos por contexto + comandos prontos
│   ├── architecture.md           # decisões arquiteturais + threading model
│   ├── tool-development.md       # guia passo a passo para nova tool
│   └── contributing.md           # PR process, commits, code style
├── scripts/
│   └── install.sh                # instala .desktop + deps no CardputerZero
├── pyproject.toml
├── Makefile
├── flint.desktop                 # registro no APPLaunch
├── run.sh                        # wrapper para APPLaunch (Exec= aponta aqui)
├── CLAUDE.md
└── README.md
```

---

## Contrato de tool (Python)

Espelha exatamente o contrato C de `~/git/flint/src/core/tool.h`:

```python
# flint/core/tool.py
from typing import Protocol
from PIL import ImageDraw, Image

class FlintTool(Protocol):
    id: str          # [a-z0-9_], max 32 chars — mesmo padrão C
    name: str
    category: str
    icon: str | None

    def init(self, ctx: "FlintContext") -> None:
        """Deve retornar rápido (< 16ms). Sem I/O bloqueante."""

    def deinit(self, ctx: "FlintContext") -> None:
        """Idempotente. Libera todos os recursos."""

    def render(self, draw: "ScaledDraw", img: Image.Image) -> None:
        """Chamado no loop de display. Desenha o estado atual da tool."""

    def on_key(self, ctx: "FlintContext", key: str) -> None:
        """Opcional. Recebe: UP, DOWN, LEFT, RIGHT, OK, KEY1..KEY5"""
```

Registro via decorador (substitui macro `FLINT_REGISTER_TOOL`):

```python
# tools/wifi/wifi_scan.py
from flint.core.tool import flint_tool

@flint_tool
class WifiScan:
    id = "wifi_scan"
    name = "Wi-Fi Scan"
    category = "wifi"
    icon = None

    def init(self, ctx): ...
    def deinit(self, ctx): ...
    def render(self, draw, img): ...
    def on_key(self, ctx, key): ...
```

Descoberta via `importlib.import_module` em `tools/**/*.py`
(substitui linker section scan do `registry.c`).

**Regras — espelhar as do flint C:**
- `init` deve retornar em < 16ms. Operações longas usam thread worker.
- `deinit` deve ser idempotente e liberar todos os recursos.
- Tools só importam `flint.core.tool` e `flint.hal.base` — sem outros módulos internos do flint.
- Hardware é acessado exclusivamente via HAL através do `FlintContext`.

---

## HAL

Interface abstrata em `flint/hal/base.py` espelhando `hal.h`:

```python
from abc import ABC, abstractmethod

class FlintHAL(ABC):
    # Wi-Fi
    @abstractmethod
    def wifi_scan(self) -> list[dict]: ...
    @abstractmethod
    def wifi_connect(self, ssid: str, password: str) -> None: ...
    @abstractmethod
    def wifi_monitor_mode(self, interface: str) -> None:
        """Levanta FlintHWLimitationError no CYW43438."""

    # Bluetooth
    @abstractmethod
    def bt_scan(self) -> list[dict]: ...
    @abstractmethod
    def bt_advertise(self, name: str) -> None: ...

    # IR
    @abstractmethod
    def ir_send(self, pattern: bytes) -> None: ...
    @abstractmethod
    def ir_receive(self, timeout: float) -> bytes: ...

    # Storage (isolado por tool via ctx)
    @abstractmethod
    def storage_get(self, ctx: "FlintContext", key: str) -> str | None: ...
    @abstractmethod
    def storage_set(self, ctx: "FlintContext", key: str, value: str) -> None: ...

    # System
    @abstractmethod
    def sys_exec(self, argv: list[str]) -> tuple[int, str]:
        """Nunca aceita string shell. Sempre argv[]. Sem shell injection."""
```

Seleção via factory:
- `FLINT_MOCK_HAL=1` → `MockHAL` (dados simulados realistas, equivalentes aos `hal_*_mock.c`)
- `FLINT_MOCK_HAL=0` ou ausente → `RealHAL`

Erros (espelhar os códigos C):

```python
class FlintError(Exception): pass
class FlintHWUnavailableError(FlintError): pass
class FlintHWLimitationError(FlintError): pass  # CYW43438 monitor mode
class FlintBusyError(FlintError): pass
class FlintTimeoutError(FlintError): pass
class FlintStorageError(FlintError): pass
```

**Regra de paridade mock/real:** PR que adiciona função real sem mock correspondente é rejeitado.

---

## Display

Resolvido em `flint/display/config.py` baseado em `FLINT_TARGET`:

| Target | Resolução | Backend |
|--------|-----------|---------|
| `cardputer` | 320×170 | PIL → RGB565 → mmap `/dev/fb0` |
| `emulator` | 320×170 | PIL → pygame window 640×340 (2× scale) |
| `flipperone` | 256×144 | `NotImplementedError` (placeholder) |

`ScaledDraw`: wrapper de `PIL.ImageDraw` com coordenadas em base **320×170**
(não usar base 128 do Raspyjack — flint-py é CardputerZero-first).

Loop de display em thread separada (padrão Raspyjack):
- **Display thread:** consome frames de uma fila, escreve no backend
- **Main thread:** input → shell → tool render → enfileira frame

Implementação do framebuffer baseada em `~/git/Raspyjack/LCD_Config.py`:
usar `mmap`, conversão PIL → RGB565 via numpy, escrita direta em `/dev/fb0`.

---

## Input

| Target | Backend | Arquivo |
|--------|---------|---------|
| `cardputer` / `rpi3b` | evdev TCA8418 (`/dev/input/eventX`) | `evdev_input.py` |
| `emulator` | pygame keyboard events | `keyboard_input.py` |
| Todos | WebSocket remoto | `remote_input.py` |

Mapeamento de teclas do emulador:

| Tecla desktop | Ação flint |
|---------------|------------|
| Setas | UP / DOWN / LEFT / RIGHT |
| Enter | OK |
| 1 / 2 / 3 | KEY1 / KEY2 / KEY3 |
| Backspace | KEY4 |
| Esc | Voltar / exit |

Implementação do evdev baseada em `~/git/Raspyjack/evdev_keys.py`:
thread de background, dicionário de estado, auto-detect do device por nome.

O main loop verifica input na ordem:
1. WebSocket (remote_input)
2. Físico (evdev ou pygame)

---

## Shell

Máquina de estados espelhando `src/shell/shell.c`:

```
MENU → (seleciona tool) → TOOL → (back/exit) → MENU
```

- **Menu:** navegação em duas camadas — categoria → tool
- **Tool screen:** instancia a tool, chama `init()`, loop de `render()` + `on_key()`
- **Transição para MENU:** chama `deinit()` na tool ativa, reconstrói menu
- Eventos de lifecycle: `pause`, `resume`, `exit_request` (equivalentes aos `CZ_EV_*`)

---

## Web component

Substituir `libmicrohttpd` por `asyncio` + `websockets`.
Manter **exatamente** as mesmas rotas de `~/git/flint/src/web/web_server.c`
para compatibilidade com o frontend existente:

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/` | `index.html` (copiar de `~/git/flint/src/web/index.html`) |
| GET | `/api/tools` | JSON list de tools registradas |
| GET | `/api/categories` | JSON list de categorias |
| GET | `/api/status` | JSON status do servidor |
| WS | `/ws/events` | Tool lifecycle events (JSON) |
| WS | `/ws/screen` | JPEG frames (screen cast) + remote key input (texto) |

Screen cast: `PIL.Image` → JPEG bytes → broadcast (substituir `libjpeg` por PIL).
Remote input: `asyncio.Queue` (substituir ring buffer lock-free do C).
Roda em thread asyncio separada, não bloqueia o display loop.

---

## APPLaunch integration

**`flint.desktop`:**
```ini
[Desktop Entry]
Name=Flint
Exec=/usr/share/flint/run.sh
Terminal=false
Sysplause=false
Type=Application
```

**`run.sh`:**
```bash
#!/bin/bash
export PYTHONPATH=/usr/share/flint
export FLINT_TARGET=cardputer
exec python3 /usr/share/flint/flint/main.py
```

**Ciclo de vida:**
- APPLaunch faz `fork` + `exec` do `run.sh`
- Pausa o próprio UI enquanto flint-py roda
- Long-press Home (5s) → `SIGINT` → `main.py` captura → `deinit` limpo → `sys.exit(0)`
- Retorno automático ao APPLaunch após `sys.exit(0)`
- **Não desabilitar APPLaunch** (diferente do Raspyjack)

---

## Developer experience

**Meta:** novo desenvolvedor clona o repo, roda 3 comandos e vê a app funcionando.

```bash
git clone https://github.com/…/flint-py
cd flint-py
make setup
make run      # abre janela pygame — sem hardware
make test     # pytest verde
```

Cada comando deve terminar em < 60 segundos. Se falhar, a mensagem de erro
deve dizer exatamente o que instalar.

### Make targets (espelhar Makefile do flint C)

| Target | Comando | Descrição |
|--------|---------|-----------|
| `setup` | `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"` | Cria venv, instala deps, verifica pygame |
| `run` | `FLINT_TARGET=emulator FLINT_MOCK_HAL=1 .venv/bin/python -m flint` | Emulador pygame, mock HAL |
| `run-real` | `FLINT_TARGET=cardputer .venv/bin/python -m flint` | Requer CardputerZero ou RPi 3B |
| `run-applaunch` | Usa czdev do flint C (opcional, ver abaixo) | Testa integração com APPLaunch |
| `test` | `.venv/bin/pytest tests/ -v` com `FLINT_MOCK_HAL=1` | Sem hardware, < 30s |
| `lint` | `.venv/bin/ruff check . && .venv/bin/mypy flint/ tools/` | Deve passar antes de PRs |
| `deploy` | `rsync + systemctl restart` | Uso: `make deploy HOST=pi@192.168.1.100` |
| `clean` | Remove `.venv/`, `__pycache__/`, `.pytest_cache/` | |

**`make setup` deve:**
```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
# Verifica pygame
.venv/bin/python -c "import pygame; pygame.init(); pygame.quit(); print('pygame OK')"
# Avisa sobre evdev (não falha no desktop — é Linux-only)
.venv/bin/python -c "import evdev; print('evdev OK')" 2>/dev/null \
  || echo "[WARN] evdev não disponível — input físico desabilitado (normal no macOS/WSL)"
```

**`make run-applaunch` (opcional):**
```makefile
CZDEV := ../flint/vendor/CardputerZero-AppBuilder/target/release/czdev
run-applaunch:
    @test -f $(CZDEV) || { \
      echo "[ERROR] czdev não encontrado."; \
      echo "        Rode: cd ../flint && make setup"; \
      echo "        Ou use 'make run' para desenvolvimento sem APPLaunch."; \
      exit 1; }
    # registra flint-py no APPLaunch e lança emulador czdev
```

**Mensagens de erro úteis:**
- pygame não instala → `"sudo apt install libsdl2-dev ou brew install sdl2"`
- evdev ausente no desktop → avisar, não falhar
- `/dev/fb0` ausente com `FLINT_TARGET=cardputer` → `"Use FLINT_TARGET=emulator para desenvolvimento"`

### pyproject.toml

```toml
[project]
name = "flint-py"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "pillow",
    "pygame",
    "websockets",
    "evdev; sys_platform == 'linux'",
    "bleak",
    "scapy",
]

[project.optional-dependencies]
dev = ["pytest", "ruff", "mypy"]

[project.scripts]
flint = "flint.main:main"
```

---

## Sem submódulos / vendors

`flint-py` não tem submódulos git nem `vendor/`. Todas as dependências
são pacotes Python (pip) ou ferramentas do sistema documentadas em
`docs/prerequisites.md`.

### Pré-requisitos por contexto

**Desenvolvimento desktop (qualquer Linux/macOS):**
```bash
# Ubuntu/Debian
sudo apt install python3.11 python3-pip python3-venv libsdl2-dev

# macOS
brew install python@3.11 sdl2
```

**Deploy no device (CardputerZero / RPi 3B):**
```bash
sudo apt install python3-pip python3-venv python3-evdev aircrack-ng python3-scapy
```

**run-applaunch (opcional):**
```bash
cd ~/git/flint && make setup   # builds czdev (~10min, Rust)
```

Documentar tudo em `docs/prerequisites.md` com tabela + comandos prontos para copiar.

---

## Testes

`pytest` com `FLINT_MOCK_HAL=1`, sem hardware:

| Arquivo | O que testa |
|---------|------------|
| `test_registry.py` | Todas as tools têm `id` válido (`[a-z0-9_]`, max 32), `name`, `category`; assinaturas `init`/`deinit`/`render`/`on_key` corretas |
| `test_hal_mock.py` | MockHAL retorna dados simulados; erros esperados (`FlintHWLimitationError` em monitor mode) |
| `test_shell.py` | Navegação menu ↔ tool; eventos de lifecycle; `deinit` chamado ao sair |
| `test_web.py` | Rotas HTTP retornam status correto; WebSocket entrega frames |

Fixtures em `conftest.py`: mock HAL, mock display (salva frames em `/tmp/` em vez de `/dev/fb0`).

---

## CLAUDE.md

Criar `CLAUDE.md` espelhando `~/git/flint/CLAUDE.md`. Incluir:

- O que é o projeto (uma linha)
- Comandos de desenvolvimento (`make setup`, `make run`, `make test`, `make lint`, `make deploy`)
- Tabela de camadas (display / input / shell / hal / tools / web)
- Contrato de tool (código Python mínimo)
- Como adicionar uma nova tool (5 passos)
- Convenção de commits (`feat(wifi): ...`)
- Links para `docs/`

---

## README.md 

Espelhar de ../flint/README.md adaptando ao novo contexto

---

## Ponto de partida — executar nesta ordem

1. Criar estrutura de diretórios e `pyproject.toml`
2. Criar `Makefile` com todos os targets documentados
3. Implementar `flint/display/` (framebuffer + pygame) — prova de conceito visual
4. Implementar `flint/input/` (evdev + keyboard)
5. Implementar `flint/hal/mock/` completo com dados simulados realistas
6. Implementar `flint/core/` (registry + tool contract + context)
7. Implementar `flint/shell/` (menu + tool_screen)
8. Portar `tools/dummy/dummy.py` como primeira tool (prova de contrato)
9. Portar `tools/wifi/wifi_scan.py`
10. Implementar `flint/web/` (server + screen cast)
11. Portar `tools/wifi/wifi_deauth.py` e `tools/system/web_server_tool.py`
12. Criar `flint.desktop`, `run.sh`, `scripts/install.sh`
13. Escrever `tests/` cobrindo registry + HAL mock + shell + web
14. Criar `CLAUDE.md`, `README.md`, `docs/prerequisites.md`, `docs/architecture.md`

Para cada decisão arquitetural não trivial, documentar em `docs/architecture.md`.

O projeto antigo flint em C será completamente descontinuado e removido
