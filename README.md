# VIRAL MASTER AI

Plataforma desktop para planejar, produzir, validar e analisar vídeos com assistência de IA. A geração audiovisual pesada será feita por provedores na nuvem; o computador local não precisa gerar vídeo por GPU.

## Estado atual

**Fundação e primeiro dashboard desktop em implementação.** O núcleo possui persistência SQLite, migrações, gerenciamento de projetos e testes automatizados. O dashboard PySide6 apresenta telemetria de CPU/RAM e projetos persistidos localmente. Integrações de IA e pipeline audiovisual ainda serão adicionados em etapas verificáveis.

## Requisitos

- Windows 10/11
- Python 3.11 ou 3.12
- Não exige GPU dedicada para o núcleo ou para o dashboard
- Geração de vídeo/imagem planejada por provedores na nuvem

## Instalação do aplicativo desktop

No PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[desktop]"
viral-master-ai-desktop
```

Para executar os testes do núcleo:

```powershell
pip install -e ".[dev]"
pytest
```

## O que já existe

- Inicialização de diretórios locais e banco SQLite.
- Migração versionada e operações transacionais de projetos.
- Arquivamento recuperável de projetos.
- Dashboard desktop com CPU, RAM e lista de projetos.
- Criação de projetos pela interface.
- Operações SQLite fora da thread gráfica para manter a janela responsiva.

## Princípios

- Sem chaves ou credenciais no código-fonte.
- Funcionalidades externas só serão marcadas como disponíveis após conexão e teste reais.
- SQLite local para funcionamento offline.
- Provedores de vídeo/imagem executados remotamente, sem exigir geração local na GTX 1060.
- Atualizações do aplicativo são feitas com todas as instâncias encerradas; upgrades simultâneos/rolling entre versões ainda não são suportados.

## Próximas etapas

1. Completar revisão e estabilização do dashboard.
2. Editar, arquivar e restaurar projetos pela interface.
3. Estúdio criativo: roteiros, personagens e storyboard.
4. Adaptadores de IA e roteamento de provedores.
5. Validação de mídia, renderização e publicação.
6. Analytics e aprendizado com experimentos reais.
