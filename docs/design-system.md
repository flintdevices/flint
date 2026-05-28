# FLINT Design System

## Overview

FLINT é um design system para interfaces minimalistas inspiradas em:

* firmware embarcado
* ferramentas de segurança ofensiva
* interfaces terminal/TUI
* dispositivos hacker
* sistemas low-level
* consoles técnicos

A UI deve parecer:

* compacta
* técnica
* objetiva
* silenciosa visualmente
* altamente consistente

A interface NÃO deve parecer:

* dashboard SaaS comum
* Bootstrap
* Material UI
* admin panel web tradicional
* app corporativo genérico

---

# Core Principles

## 1. Minimalismo extremo

Cada tela deve conter apenas o necessário.

Evitar:

* excesso de containers
* excesso de bordas
* excesso de labels
* excesso de texto
* excesso de ícones

Priorizar:

* espaço negativo
* alinhamento
* contraste
* foco visual

---

## 2. Firmware-first UI

A interface deve parecer parte de um dispositivo dedicado.

Características:

* elementos compactos
* navegação simples
* foco em teclado
* feedback visual discreto
* aparência operacional/tática

---

## 3. Alto contraste

A hierarquia visual depende de:

* brilho
* contraste
* tipografia
* glow sutil
* espaçamento

Não depende de:

* gradientes
* sombras pesadas
* cards exagerados
* decoração

---

# Color System

## Backgrounds

| Token                  | Value     |
| ---------------------- | --------- |
| `--color-void`         | `#070810` |
| `--color-bg-primary`   | `#0D0D1A` |
| `--color-bg-secondary` | `#13141F` |
| `--color-bg-elevated`  | `#1A1B28` |

---

## Stone Palette

| Token               | Value     |
| ------------------- | --------- |
| `--color-stone-900` | `#0F1018` |
| `--color-stone-800` | `#161722` |
| `--color-stone-700` | `#1C1D2E` |
| `--color-stone-600` | `#252638` |
| `--color-stone-500` | `#2E3048` |
| `--color-stone-400` | `#3A3C54` |
| `--color-stone-300` | `#4E5070` |
| `--color-stone-200` | `#7880A0` |
| `--color-stone-100` | `#A8AEBF` |
| `--color-stone-050` | `#D4D8E8` |

---

## Cyan Accent

Cor principal da marca.

| Token              | Value     |
| ------------------ | --------- |
| `--color-cyan-500` | `#00FFCC` |
| `--color-cyan-400` | `#33FFD6` |
| `--color-cyan-300` | `#66FFE0` |
| `--color-cyan-600` | `#00CCA3` |
| `--color-cyan-700` | `#009977` |

---

## Semantic Colors

| Purpose | Value     |
| ------- | --------- |
| Success | `#00FF9D` |
| Warning | `#FFB800` |
| Error   | `#FF3B5C` |
| Info    | `#00CCFF` |

---

# Typography

## Font Families

### Display Font

Use para:

* títulos
* branding
* headers
* identidade

```css
font-family: 'Orbitron', monospace;
```

---

### UI / Code Font

Use para:

* corpo
* menus
* inputs
* terminal
* logs
* labels

```css
font-family: 'JetBrains Mono', monospace;
```

---

# Typography Scale

| Token       | Size |
| ----------- | ---- |
| `text-xs`   | 10px |
| `text-sm`   | 12px |
| `text-base` | 14px |
| `text-md`   | 16px |
| `text-lg`   | 18px |
| `text-xl`   | 22px |
| `text-2xl`  | 28px |
| `text-3xl`  | 36px |
| `text-4xl`  | 48px |
| `text-5xl`  | 64px |

---

# Spacing System

Base unit = 4px

| Token      | Value |
| ---------- | ----- |
| `space-1`  | 4px   |
| `space-2`  | 8px   |
| `space-3`  | 12px  |
| `space-4`  | 16px  |
| `space-5`  | 20px  |
| `space-6`  | 24px  |
| `space-8`  | 32px  |
| `space-10` | 40px  |
| `space-12` | 48px  |
| `space-16` | 64px  |
| `space-20` | 80px  |
| `space-24` | 96px  |

---

# Borders

Interface deve ser sharp.

Evitar bordas arredondadas excessivas.

| Token         | Value |
| ------------- | ----- |
| `radius-none` | 0px   |
| `radius-sm`   | 2px   |
| `radius-md`   | 4px   |
| `radius-lg`   | 6px   |

---

# Glow & Shadows

Glow cyan é usado para:

* foco
* item selecionado
* estado ativo
* ação principal

Nunca exagerar.

## Glow Tokens

```css
--glow-cyan-sm
--glow-cyan-md
--glow-cyan-lg
```

---

# Motion

Animações devem ser:

* rápidas
* discretas
* funcionais
* sem efeitos cinematográficos

## Timing

| Token  | Value |
| ------ | ----- |
| fast   | 120ms |
| base   | 220ms |
| slow   | 380ms |
| slower | 600ms |

---

# Layout Rules

## Header

Toda tela deve possuir:

* barra superior fina
* título pequeno à esquerda
* status/hora à direita
* altura compacta

### Exemplo

```text
Ping                              07:26
```

---

## Main Area

A área central deve:

* ter muito espaço vazio
* centralizar o conteúdo principal
* evitar grids complexos
* evitar múltiplos painéis

---

## Footer Actions

Ações importantes devem ficar:

* canto inferior direito
* compactas
* curtas

### Exemplos

```text
[OK] Run
[OK] Save
[OK] Connect
```

---

# Navigation

## Regras

* simples
* discreta
* baseada em seleção
* sem sidebars pesadas

### Navegação lateral

```text
<     ICON     >
```

### Indicadores

```text
• ○ ○
```

---

# Inputs

## Estilo

Inputs devem parecer:

* configuração embarcada
* shell terminal
* firmware setup screen

### Formato esperado

```text
Host       [8.8.8.8]
Timeout    [2]
Count      [4]
```

---

## Focus State

Quando selecionado:

* glow cyan
* texto brilhante
* destaque claro
* cursor evidente

---

# Buttons

## Regras

Botões NÃO devem parecer HTML default.

Devem parecer:

* comandos
* ações firmware
* labels operacionais

---

## Variants

### Primary

* cyan
* glow discreto
* ação principal

### Outline

* transparente
* borda cyan

### Ghost

* mínimo visual

### Danger

* vermelho
* usado raramente

---

# Cards

Cards devem:

* ser raros
* discretos
* baixos em contraste
* compactos

Evitar:

* cards gigantes
* sombras pesadas
* excesso de padding

---

# Alerts

Alertas devem:

* ser compactos
* focados em status
* sem excesso visual

---

# Code Blocks

Blocos de código devem:

* parecer terminal
* usar JetBrains Mono
* fundo escuro profundo
* syntax highlight minimalista

---

# Interaction Rules

## Hover

Hover deve:

* alterar brilho
* alterar contraste
* nunca usar animações exageradas

---

## Active

Estado ativo:

* cyan
* glow
* destaque forte

---

## Disabled

Estado desabilitado:

* baixo contraste
* aparência apagada
* sem glow

---

# Responsiveness

A UI deve funcionar em:

* desktop
* displays pequenos
* dispositivos embarcados
* telas low-resolution

Priorizar:

* simplicidade
* compactação
* legibilidade

---

# Architectural Guidelines

## Required

Criar:

* design tokens centralizados
* theme provider
* componentes reutilizáveis
* sistema consistente de spacing
* sistema consistente de tipografia

---

## Avoid

Evitar:

* inline styles
* valores hardcoded
* múltiplas variações desnecessárias
* estilos locais repetidos
* componentes específicos demais

---

# Component Patterns

## Screen Structure

Todas as telas devem seguir:

```text
┌────────────────────────────┐
│ TITLE                07:26 │
├────────────────────────────┤
│                            │
│                            │
│         CONTENT            │
│                            │
│                            │
├────────────────────────────┤
│                    [OK]Run │
└────────────────────────────┘
```

---

# Visual Identity

A interface deve transmitir:

* precisão
* controle
* engenharia
* segurança ofensiva
* ferramenta especializada

Nunca:

* casual
* divertida
* corporativa
* “friendly SaaS”

---

# UI Tone

A UI deve parecer:

* silenciosa
* fria
* técnica
* eficiente
* operacional

Pouco texto.
Pouca decoração.
Muito controle visual.
