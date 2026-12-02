import re
from itertools import batched, dropwhile, takewhile

from flux_sdk.network import (
    ConnectionDTO,
    IntermediateDTO,
    PipeDTO,
    PrimaryDTO,
    Segment,
    System,
)
from pydantic import BaseModel, TypeAdapter
from pydantic.aliases import AliasChoices
from pydantic.fields import Field

__all__ = [
    "convert",
    "segmentDataToSegment",
    "splitPrimaryConnection",
    "splitPrimaryIntermediate",
    "stationDataToStation",
    "toNetwork",
    "addRnToNetwork",
]


BASIN = re.compile(r"^B[ÁA]CIA: .*$", re.IGNORECASE)
COLLECTION = re.compile(r"^COLETOR: \d+$", re.IGNORECASE)

# StationNames
MANHOLE = re.compile(r"^SB\d+-\d+$", re.IGNORECASE)
INTERMEDIATE = re.compile(r"^\d+-\d+E\d+$", re.IGNORECASE)
STEP_DROP = re.compile(r"^TQ\s\d(?:[.,]\d+)?$", re.IGNORECASE)
DROP_PIPE = re.compile(r"^DG\s\d(?:[.,]\d+)?$", re.IGNORECASE)

# SegmentsSyntaxe
COMP_DIAM = re.compile(r"^(\d+)-(\d+)$", re.IGNORECASE)

IGNORE = {"OBS", "CTJ", "CCJ", "PRFJ"}

STATION_HEADER = {"PVM", "CTM", "CCM", "PRFM"}

SEGMENT_HEADER = {
    "COL-TRE",
    "COMP-DIAM",
    "DECLIV",
    "ACUMUL.",
    "VAZÃO (l/s)",
    "MATERIAL",
}


class StationData(BaseModel):
    id: str
    terrain: float
    invert: float
    depth: float


class SegmentData(BaseModel):
    id: str
    length: float
    diam: float
    slope: float
    flowRate: float
    material: str


class Position(BaseModel):
    x: float = Field(validation_alias=AliasChoices("x", "X"))
    y: float = Field(validation_alias=AliasChoices("y", "Y"))


class TextEntity(BaseModel):
    Content: str
    Coordinates: Position


class PlantRnDto(BaseModel):
    Pv: str
    Rn: str


ENTITY_LIST_ADAPTER = TypeAdapter(list[TextEntity])


def _setupData(rawData: list[TextEntity]):
    """Ordena e filtra as entidades textuais brutas até o início da próxima bacia.

    Args:
        rawData: Lista de entidades de texto extraídas com suas coordenadas.

    Returns:
        Lista filtrada de entidades iniciando em ``"PVM"``, encerrando antes de
        uma correspondência de ``BASIN`` e removendo itens presentes em
        ``IGNORE``.
    """

    # This is added since although softwares like ZwCAD stores a double for their coordinates, the user can only work with three
    # decimal numbers. And people usually work with that but their actuall representation might be wrong, so to not cause any confusion
    # for the end user we'll work with what they can see instead of what is actually stored. The lack of pression doesn't matter here
    # so it's okay to use float instead of Decimal. Also, we're not calculing anything here, only comparisions, so problems with float
    # is not that import for us.
    for entity in rawData:
        entity.Coordinates.x = round(entity.Coordinates.x, 3)
        entity.Coordinates.y = round(entity.Coordinates.y, 3)

    data = sorted(rawData, key=lambda item: (-item.Coordinates.y, item.Coordinates.x))

    data = list(
        filter(
            lambda v: v.Content not in IGNORE,
            takewhile(
                lambda v: re.search(BASIN, v.Content) is None,
                dropwhile(lambda v: v.Content != "PVM", data),
            ),
        )
    )

    return data


def _batchEntitiesHorizontally(
    entities: list[TextEntity], headers: set[str]
) -> list[list[TextEntity]]:
    batchedStation: list[list[TextEntity]] = []

    batch: list[TextEntity] = []
    for entity in entities:
        if entity.Content in headers and len(batch) > 0:
            batchedStation.append(batch)
            batch = []

        batch.append(entity)

    return batchedStation


def _splitData(entities: list[TextEntity]):
    """Separa, ordena verticalmente e agrupa entidades em estações e trechos.

    Args:
        entities: Lista de entidades textuais já filtradas por ``setupData``.

    Returns:
        Tupla ``(stations, segments)`` contendo as listas formatadas de
        ``StationData`` e ``SegmentData``.
    """
    shouldCapture = False

    stationData: list[TextEntity] = []
    segmentData: list[TextEntity] = []

    for value in entities:
        if not shouldCapture and value.Content == "COL-TRE":
            shouldCapture = True

        if shouldCapture:
            if value.Content == "ESTACAS":
                shouldCapture = False
                stationData.append(value)
            else:
                segmentData.append(value)
        else:
            stationData.append(value)

    # This pice of code tries to fix the Y axis and sort it again in case groups like the PRFM are not perfectly aligned.
    # It's only meant to fix some small differences only.
    stationHorizontalBatch = _batchEntitiesHorizontally(
        stationData, STATION_HEADER | {"ESTACAS"}
    )
    segmentHorizontalBatch = _batchEntitiesHorizontally(segmentData, SEGMENT_HEADER)

    stationLinesNotAligned = _notAlignedBatches(stationHorizontalBatch, True)
    segmentLinesNotAligned = _notAlignedBatches(segmentHorizontalBatch, True)

    if len(stationLinesNotAligned) > 0:
        _alignBatchesInPlace(stationLinesNotAligned, False)
    if len(segmentLinesNotAligned) > 0:
        _alignBatchesInPlace(segmentLinesNotAligned, False)

    # Verticalize the data
    stationData = sorted(stationData, key=lambda v: (v.Coordinates.x, -v.Coordinates.y))
    segmentData = sorted(segmentData, key=lambda v: (v.Coordinates.x, -v.Coordinates.y))

    # Remove headers
    stationData = stationData[len(STATION_HEADER) + 1 :]
    segmentData = segmentData[len(SEGMENT_HEADER) :]

    groupedStationData = [
        list(batch) for batch in batched(stationData, len(STATION_HEADER))
    ]
    groupedSegmentData = [
        list(batch) for batch in batched(segmentData, len(SEGMENT_HEADER))
    ]

    # If any batch is unaligned, we try to fix it and sort it again, this might be enough
    # to get around some lists that are not completely aligned.
    stationsNotAligned = _notAlignedBatches(groupedStationData, True)
    segmentsNotAligned = _notAlignedBatches(groupedSegmentData, True)

    if len(stationsNotAligned) > 0:
        _alignBatchesInPlace(stationsNotAligned, True)
    if len(segmentsNotAligned) > 0:
        _alignBatchesInPlace(segmentsNotAligned, True)

    stations: list[StationData] = list(map(_stationFormat, groupedStationData))
    segments: list[SegmentData] = list(map(_segmentFormat, groupedSegmentData))

    return stations, segments


def _alignBatchesInPlace(batches: list[list[TextEntity]], x_asis: bool):
    """Takes a batch already organized and align the X position of them.

    Args:
        Batched entities already sorted and organized from the `_splitData` function before the map.
        x_axis: True for X False for Y
    Returns:
        Nothing, this is an impure functions :(
    """

    for batch in batches:
        reference = batch[0].Coordinates.x if x_asis else batch[0].Coordinates.y

        remaining = batch[1:]

        for cur in remaining:
            if x_asis:
                cur.Coordinates.x = reference
            else:
                cur.Coordinates.y = reference

        batch.sort(
            key=lambda v: (
                (v.Coordinates.x, -v.Coordinates.y)
                if x_asis
                else (-v.Coordinates.y, v.Coordinates.x)
            )
        )


def _notAlignedBatches(batches: list[list[TextEntity]], x_axis: bool):
    """This function is meant to help debug some entities and give the user/developer a quicker way if the entities are aligned

    Args:
        Batched entities already sorted and organized from the `_splitData` function before the map.
        x_axis: True for X False for Y
    Returns:
        A list contaning the batches that are not aligned.
    """

    notAlignedBatches: list[list[TextEntity]] = []

    for batch in batches:
        reference = batch[0].Coordinates.x if x_axis else batch[0].Coordinates.y

        remaining = batch[1:]

        notAligned = any(
            (entity.Coordinates.x if x_axis else entity.Coordinates.y) != reference
            for entity in remaining
        )

        if notAligned:
            notAlignedBatches.append(batch)

    return notAlignedBatches


def _stationFormat(station: list[TextEntity]) -> StationData:
    """Converte um lote de entidades de estação em um modelo ``StationData``.

    Args:
        station: Lista com os campos da estação na ordem esperada.

    Returns:
        Instância de ``StationData`` com identificador e cotas/profundidade
        convertidos para ``float``.
    """
    if INTERMEDIATE.search(station[-1].Content):
        station = station[-1:] + station[:-1]

    result = StationData(
        id=station[0].Content,
        terrain=float(station[1].Content),
        invert=float(station[2].Content),
        depth=float(station[3].Content),
    )

    return result


def _segmentFormat(segment: list[TextEntity]) -> SegmentData:
    """Converte um lote de entidades de trecho em um modelo ``SegmentData``.

    Args:
        segment: Lista com os campos do trecho conforme ``SEGMENT_HEADER``.

    Returns:
        Instância de ``SegmentData`` com comprimento, diâmetro, declividade,
        vazão e material extraídos.

    Raises:
        ValueError: Se o valor de ``COMP-DIAM`` não corresponder ao padrão
            ``COMP_DIAM``.
    """
    match = COMP_DIAM.search(segment[1].Content)

    if match is None:
        raise ValueError(
            f"Não foi possível encontrar o Comprimento e Diametro do valor: {segment[1].Content}"
        )

    length = float(match.group(1))
    diam = float(match.group(2))

    # The order is: ID, LENGTH-DIAM, SLOPE, ACUMUL., FLOW RATE, MATERIAL
    result = SegmentData(
        id=segment[0].Content,
        length=length,
        diam=diam,
        slope=float(segment[2].Content),
        flowRate=float(segment[4].Content),
        material=segment[5].Content,
    )

    return result


def stationDataToStation(station: StationData) -> PrimaryDTO | IntermediateDTO:
    """Converte um ``StationData`` em entidade de rede ``Primary`` ou ``Intermediate``.

    Args:
        station: Dados estruturados da estação.

    Returns:
        Instância de ``Intermediate`` se o ID corresponder a ``INTERMEDIATE``,
        ou ``Primary`` caso contrário.
    """
    if INTERMEDIATE.search(station.id):
        result = IntermediateDTO(
            ID=station.id,
            TerrainLevel=station.terrain,
            InvertLevel=station.invert,
            Depth=station.depth,
        )
    else:
        result = PrimaryDTO(
            ID=station.id,
            TerrainLevel=station.terrain,
            InvertLevel=station.invert,
            Depth=station.depth,
            UpstreamManholes=None,
            DownstreamConnection=None,
        )

    return result


def segmentDataToSegment(segment: SegmentData) -> Segment:
    """Converte um ``SegmentData`` em um modelo ``Segment`` da rede.

    Args:
        segment: Dados estruturados do trecho.

    Returns:
        Instância de ``Segment`` configurada com ``Pipe`` e conexões/estacas
        intermediárias inicialmente vazias (``None``).
    """
    result = Segment(
        ID=segment.id,
        Connection=None,
        Pipe=PipeDTO(
            Material=segment.material,
            Length=segment.length,
            Slope=segment.slope,
            Diameter=segment.diam,
        ),
        Intermediates=None,
        IntermediateDistance=None,
    )

    return result


def splitPrimaryIntermediate(stations: list[PrimaryDTO | IntermediateDTO]):
    """Separa estações convertidas em listas de ``Primary`` e ``Intermediate``.

    Args:
        stations: Lista mista de instâncias ``Primary`` e ``Intermediate``.

    Returns:
        Tupla ``(primaries, intermediates)`` com as duas listas separadas.
    """
    primaries: list[PrimaryDTO] = []
    intermediates: list[IntermediateDTO] = []

    for station in stations:
        if isinstance(station, PrimaryDTO):
            primaries.append(station)
        else:
            intermediates.append(station)

    return primaries, intermediates


def splitPrimaryConnection(primaries: list[PrimaryDTO]):
    """Separa estações ``Primary`` entre poços de visita e conexões de queda.

    Args:
        primaries: Lista de estações do tipo ``Primary``.

    Returns:
        Tupla ``(manholes, connections)`` contendo poços (``manholes``) e
        dispositivos ``TQ``/``DG`` (``connections``).
    """
    manholes: list[PrimaryDTO] = []
    connections: list[PrimaryDTO] = []

    for primary in primaries:
        if STEP_DROP.search(primary.ID) or DROP_PIPE.search(primary.ID):
            connections.append(primary)
        else:
            manholes.append(primary)

    return manholes, connections


def _joinStationSegment(
    stations: list[PrimaryDTO | IntermediateDTO], segments: list[Segment]
) -> System:
    """Monta o grafo da rede associando estações, conexões e intermediárias aos trechos.

    Args:
        stations: Sequência ordenada de estações (``Primary`` e ``Intermediate``).
        segments: Lista de segmentos da rede na ordem de fluxo.

    Returns:
        Instância de ``System`` com poços primários conectados (montante/jusante),
        estações intermediárias vinculadas aos trechos e conexões registradas.
    """
    primaries, intermediates = splitPrimaryIntermediate(stations)

    primaries, connections = splitPrimaryConnection(primaries)

    # Add connection
    currentSegment = 0
    for connection in connections:
        if STEP_DROP.search(connection.ID):
            segments[currentSegment].Connection = ConnectionDTO(
                kind="TQ", InvertLevel=connection.InvertLevel
            )
            currentSegment += 1
        elif DROP_PIPE.search(connection.ID):
            segments[currentSegment].Connection = ConnectionDTO(
                kind="DG", InvertLevel=connection.InvertLevel
            )
            currentSegment += 1

    # Connect Sections
    montante_idx = 0
    jusante_idx = 1
    segment_idx = 0
    while jusante_idx < len(primaries):
        segments[segment_idx].IntermediateDistance = 20  # This is the DEFAULT

        primaries[montante_idx].DownstreamConnection = (
            primaries[jusante_idx].ID,
            segments[segment_idx].ID,
        )

        jusante = primaries[jusante_idx]

        if jusante.UpstreamManholes is None:
            jusante.UpstreamManholes = []

        jusante.UpstreamManholes.append(primaries[montante_idx].ID)

        montante_idx += 1
        jusante_idx += 1
        segment_idx += 1

    # Add the Intermediate Sections to their respective Segments
    currentSegment = -1  # The first should always not be a Intermediate
    for station in stations:
        if isinstance(station, IntermediateDTO):
            segment = segments[currentSegment]

            if segment.Intermediates is None:
                segment.Intermediates = []

            segment.Intermediates.append(station.ID)
        elif MANHOLE.search(
            station.ID
        ):  # Only increase it if a manhole is found. It shouldn't increase if it's a Connection
            currentSegment += 1

    return System(Primary=primaries, Intermediates=intermediates, Segments=segments)


def toNetwork(station: list[StationData], segment: list[SegmentData]):
    """Converte listas de ``StationData`` e ``SegmentData`` em um ``System``.

    Args:
        station: Lista de dados de estação formatados.
        segment: Lista de dados de trecho formatados.

    Returns:
        Instância de ``System`` gerada por ``_joinStationSegment``.
    """
    stations = list(map(stationDataToStation, station))
    segments = list(map(segmentDataToSegment, segment))

    result = _joinStationSegment(stations, segments)

    return result


def addRNToNetwork(network: System, pvRn: list[PlantRnDto]):
    """Recebe um Network e apenas adiciona os RN mais próximo ao PV de acordo com a lista de PvRn
    Args:
        network: Um Sistema de Network pronto.
        pvRn: Umas mostrando qual RN pertence a qual PV
    """
    for rel in iter(pvRn):
        node = network.get_primary(rel.Pv)

        if node is None:
            continue

        if node.psets is None:
            node.psets = {}

        topo = node.psets.setdefault("Topo", {})
        topo["RN"] = rel.Rn


def convert(entities: list[TextEntity]):
    """Executa o pipeline completo de conversão de ``TextEntity`` para ``System``.

    Args:
        entities: Lista bruta de entidades textuais extraídas.

    Returns:
        Instância de ``System`` representando a rede montada.
    """
    entities = _setupData(entities)
    stationData, segmentData = _splitData(entities)

    network = toNetwork(stationData, segmentData)

    return network


def _main():
    """Lê um arquivo JSON de ``TextEntity``, converte para ``System`` e imprime o JSON.

    Returns:
        Instância de ``System`` resultante da conversão.
    """

    if len(sys.argv) < 2:
        raise SystemExit("Uso: python main.py <entrada.json> [saida.json]")

    jsonFilePath = sys.argv[1]
    outputFilePath = sys.argv[2] if len(sys.argv) > 2 else None

    with open(jsonFilePath, "r", encoding="utf-8") as file:
        content = file.read()
        adapter = TypeAdapter(list[TextEntity])

        entities = adapter.validate_json(content)

        result = convert(entities)

        if outputFilePath:
            with open(outputFilePath, "w", encoding="utf-8") as outputFile:
                outputFile.write(
                    result.model_dump_json(indent=2, by_alias=True, exclude_none=True)
                )
        else:
            print(result.model_dump_json(indent=2, by_alias=True, exclude_none=True))


if __name__ == "__main__":
    import sys

    _main()
