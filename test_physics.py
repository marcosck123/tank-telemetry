"""
Testes de invariantes de física do simulador de tanques.

Cada teste trava uma propriedade que precisa valer para QUALQUER leitura publicada,
independente de horário, ruído aleatório ou combinação de cenários. São os limites
que um sistema ATG real nunca pode violar (volume impossível, nível incoerente) e
que clique manual no painel não garante sob refactor.

Estratégia:
- Usamos os tanques default que o próprio Simulator monta a partir de Settings(),
  então não dependemos de nomes internos de config.
- A passagem de tempo é determinística: manipulamos apenas `started_at` dos cenários
  (jogando para o passado) para forçar a fração desejada — sem sleep, sem depender do
  relógio de parede.

Rodar:  pytest -v
"""
import time

import pytest

from main import (
    Simulator,
    Settings,
    DescargaRequest,
    VazamentoRequest,
    AguaRequest,
)


@pytest.fixture
def sim() -> Simulator:
    """Simulador com os tanques default de Settings()."""
    s = Simulator(Settings())
    assert s.tanks, "esperava ao menos um tanque default"
    return s


def _primeiro_tanque(sim: Simulator):
    """Retorna (tank_id, TankState) do primeiro tanque. O TankState é o objeto real
    dentro de sim.tanks, então mutar seus campos afeta o simulador de fato."""
    tank_id = next(iter(sim.tanks))
    return tank_id, sim.tanks[tank_id]


def _leitura_do(leituras, tank_id):
    return next(l for l in leituras if l.tank_id == tank_id)


# --- Invariante 1: volume nunca fica negativo ------------------------------

def test_volume_nunca_fica_negativo(sim):
    tank_id, estado = _primeiro_tanque(sim)

    # Tanque quase vazio + vazamento agressivo por vários ticks; o consumo por
    # venda ainda roda por cima. Sem o clamp, o volume iria a negativo.
    estado.volume_l = 10.0
    cenario = sim.iniciar_vazamento(
        VazamentoRequest(tank_id=tank_id, taxa_l_min=5000.0, duracao_s=10_000)
    )
    cenario.started_at = time.monotonic()  # ativo durante todos os ticks

    for _ in range(30):
        leituras = sim.tick()
        leitura = _leitura_do(leituras, tank_id)
        assert leitura.volume_l >= 0.0
        assert sim.tanks[tank_id].volume_l >= 0.0


# --- Invariante 2: volume nunca passa da capacidade ------------------------

def test_volume_nunca_passa_da_capacidade(sim):
    tank_id, estado = _primeiro_tanque(sim)
    cap = estado.config.capacidade_l

    estado.volume_l = cap * 0.95
    # Descarga absurda (5x a capacidade) com fração cheia: sem clamp, estouraria.
    cenario = sim.iniciar_descarga(
        DescargaRequest(tank_id=tank_id, litros=cap * 5, duracao_s=100)
    )
    cenario.started_at = time.monotonic() - 10_000  # fração = 1.0 já neste tick

    leituras = sim.tick()
    leitura = _leitura_do(leituras, tank_id)
    assert leitura.volume_l <= cap
    assert sim.tanks[tank_id].volume_l <= cap


# --- Invariante 3: descarga é rampa, não degrau ----------------------------

def test_descarga_e_rampa_nao_degrau(sim):
    tank_id, estado = _primeiro_tanque(sim)
    cap = estado.config.capacidade_l

    # Espaço de sobra para a descarga caber sem bater no teto (clamp).
    estado.volume_l = cap * 0.3
    litros = 1000.0
    duracao = 100.0

    volume_antes = estado.volume_l
    cenario = sim.iniciar_descarga(
        DescargaRequest(tank_id=tank_id, litros=litros, duracao_s=duracao)
    )
    # Metade do tempo decorrido -> só metade dos litros deve ter entrado.
    cenario.started_at = time.monotonic() - (duracao / 2)

    sim.tick()
    entrou = sim.tanks[tank_id].volume_l - volume_antes

    # Um degrau teria adicionado os 1000 L de uma vez. Uma rampa adiciona ~500.
    # A faixa cobre o consumo de um tick e o ruído.
    assert 400.0 < entrou < 600.0, f"esperava ~500 L (rampa), veio {entrou:.1f}"


# --- Invariante 4: vazamento drena ALÉM do consumo normal ------------------

def test_vazamento_drena_alem_do_consumo(sim):
    tank_id, estado = _primeiro_tanque(sim)
    cap = estado.config.capacidade_l

    estado.volume_l = cap * 0.6
    taxa = 600.0  # L/min
    tick_s = sim.settings.tick_seconds
    componente_vazamento = taxa * (tick_s / 60.0)  # litros drenados só pelo vazamento

    volume_antes = estado.volume_l
    cenario = sim.iniciar_vazamento(
        VazamentoRequest(tank_id=tank_id, taxa_l_min=taxa, duracao_s=100)
    )
    cenario.started_at = time.monotonic()  # ativo

    sim.tick()
    caiu = volume_antes - sim.tanks[tank_id].volume_l

    # A queda tem que ser AO MENOS o componente do vazamento (o consumo só soma
    # por cima). Prova que vazamento é "além do consumo", não "em vez de".
    assert caiu >= componente_vazamento * 0.9, (
        f"esperava queda >= {componente_vazamento:.1f} L do vazamento, veio {caiu:.1f}"
    )


# --- Invariante 5: entrada de água eleva agua_mm ---------------------------

def test_agua_eleva_nivel_de_agua(sim):
    tank_id, estado = _primeiro_tanque(sim)

    agua_antes = estado.agua_mm
    mm = 20.0
    cenario = sim.iniciar_agua(AguaRequest(tank_id=tank_id, mm=mm))
    # Passa a rampa inteira (valor grande no passado) -> fração = 1.0, sem
    # depender da constante interna AGUA_RAMP_S.
    cenario.started_at = time.monotonic() - 10_000

    sim.tick()
    subiu = sim.tanks[tank_id].agua_mm - agua_antes

    assert subiu == pytest.approx(mm, abs=1.0), (
        f"esperava +{mm} mm de água, veio {subiu:.2f}"
    )


# --- Invariante 6: nivel_mm sempre coerente com volume_l -------------------

def test_nivel_mm_coerente_com_volume(sim):
    # Para cada tanque, o nível publicado tem que ser exatamente a conversão
    # linear do volume pela geometria do tanque. Quem abre o payload não pode
    # ver volume e nível se contradizendo.
    leituras = sim.tick()
    for leitura in leituras:
        cfg = sim.tanks[leitura.tank_id].config
        vol = sim.tanks[leitura.tank_id].volume_l
        esperado = round((vol / cfg.capacidade_l) * cfg.altura_max_mm)
        assert leitura.nivel_mm == esperado
