# TokenTide

**LimitBar para Windows.** Widget de desktop que mostra, na lateral da tela, quanto você já usou dos limites do **Claude** (Claude Code / claude.ai) e do **Codex** (OpenAI).

![Faixa fina e card aberto](docs/preview.png)

- **Faixa fina** na borda da tela, com anéis: anel de fora = sessão de 5h, anel de dentro = semana.
- **Card completo** com barras, percentual e quanto falta para cada limite reiniciar.
- Clique em **‹** para abrir (o card estica para o lado) e em **›** para voltar.
- Cores de alerta: amarelo a partir de 70%, vermelho a partir de 90%.
- Fica sempre no topo, ancorado no canto inferior direito, e nunca sai da área visível.

*English: a small always-on-top Windows widget showing your Claude and Codex usage limits (5-hour session and weekly), inspired by CodexBar for macOS.*

## Requisitos

- Windows 10 ou 11
- [Claude Code](https://docs.claude.com/en/docs/claude-code) instalado (o comando `claude` no terminal), para os limites do Claude
- App do Codex usado pelo menos uma vez, para os limites do Codex
- [Python 3.10+](https://www.python.org/downloads/windows/). Na instalação, marque **Add python.exe to PATH**. Ou instale pelo terminal:

  ```powershell
  winget install Python.Python.3.12
  ```

## Instalação

Abra o **PowerShell** e cole:

```powershell
irm https://raw.githubusercontent.com/splitrobh-ai/tokentide/main/tokentide.pyw -OutFile "$env:TEMP\tokentide.pyw"; python "$env:TEMP\tokentide.pyw" --install
```

O instalador:

- instala o Pillow, se faltar;
- copia o widget para `%LOCALAPPDATA%\TokenTide\app`;
- liga a inicialização com o Windows (dá para desligar no menu do botão direito);
- cria o atalho **TokenTide** no menu Iniciar;
- abre o widget.

Também dá para baixar a [última versão](https://github.com/splitrobh-ai/tokentide/releases/latest), extrair o zip e rodar `python tokentide.pyw --install` dentro da pasta.

### Desinstalar

```powershell
python "$env:LOCALAPPDATA\TokenTide\app\tokentide.pyw" --uninstall
```

Remove o widget, o atalho, a inicialização e as configurações.

### Por que não tem .exe?

O Windows 11 com **Smart App Control** ligado bloqueia programas sem assinatura digital, e um `.exe` gerado pelo PyInstaller não tem assinatura. O TokenTide roda pelo Python, que é assinado, então funciona em qualquer configuração. Quem quiser gerar o `.exe` mesmo assim pode rodar `.\build.ps1`.

## Primeiro uso

1. Abra o widget. Ele aparece no canto inferior direito.
2. Se o Claude mostrar **Entrar**, clique. Abre uma janela com `claude auth login`, que abre o navegador para você fazer login.
3. Depois do login, o widget atualiza sozinho em poucos segundos.
4. O Codex não precisa de login: os dados vêm dos registros locais do app.

## Comandos

| Ação | Como |
| --- | --- |
| Abrir / fechar o card | Clique em ‹ ou ›, ou duplo clique |
| Mover | Arraste com o botão esquerdo (a posição fica salva) |
| Atualizar agora | Botão ↻ no card ou menu do botão direito |
| Trocar estilo da faixa | Botão direito > Estilo da faixa (Anéis, Barras, Números) |
| Iniciar com o Windows | Botão direito > Iniciar com o Windows |
| Fechar | Botão direito > Sair |

## Como funciona

| Fonte | De onde vem | Frequência |
| --- | --- | --- |
| Claude | `GET https://api.anthropic.com/api/oauth/usage`, com o login do Claude Code em `%USERPROFILE%\.claude\.credentials.json` | a cada 3 min |
| Codex | último evento `rate_limits` em `%USERPROFILE%\.codex\sessions\**\rollout-*.jsonl` | a cada 30 s |

- Seu token do Claude **nunca sai do seu PC**, exceto na chamada para `api.anthropic.com`. Nada é enviado para outro lugar.
- Configuração e ícones ficam em `%LOCALAPPDATA%\TokenTide`.
- Os logos não vêm junto com o código. Na primeira execução, o widget extrai os ícones dos apps Claude e Codex instalados no seu PC. Sem os apps, ele mostra bolinhas coloridas no lugar.

## Limitações

- O endpoint de uso do Claude é **interno e não documentado**. A Anthropic pode mudá-lo a qualquer momento, e aí a parte do Claude para de funcionar até o widget ser atualizado.
- O login do Claude Code vence de tempos em tempos. O widget tenta renovar pelo próprio `claude`. Se não conseguir, o botão **Entrar** volta a aparecer.
- Os números do Codex só mudam depois que você usa o Codex, porque vêm dos registros das sessões.
- Só funciona no Windows.

## Aviso

Projeto independente, sem ligação com a Anthropic ou a OpenAI. Claude é marca da Anthropic. Codex e OpenAI são marcas da OpenAI.

## Licença

[MIT](LICENSE)
