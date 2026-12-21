
"""Central registry for AlphaLab financial instruments."""

from core.instruments.instrument import AssetClass, Instrument


class InstrumentRegistry:
    """Store, retrieve and filter registered instruments."""

    def __init__(self) -> None:
        self._instruments: dict[str, Instrument] = {}

    def register(self, instrument: Instrument) -> None:
        """Register an instrument, rejecting duplicate identifiers."""
        if not isinstance(instrument, Instrument):
            raise TypeError("instrument must be an Instrument instance.")

        key = instrument.instrument_id

        if key in self._instruments:
            raise ValueError(
                f"Instrument already registered: {key}"
            )

        self._instruments[key] = instrument

    def get(self, instrument_id: str) -> Instrument:
        """Retrieve an instrument by its stable identifier."""
        if not isinstance(instrument_id, str):
            raise TypeError("instrument_id must be a string.")

        key = instrument_id.strip().upper()

        try:
            return self._instruments[key]
        except KeyError:
            raise KeyError(f"Instrument not found: {key}") from None

    def remove(self, instrument_id: str) -> Instrument:
        """Remove and return a registered instrument."""
        if not isinstance(instrument_id, str):
            raise TypeError("instrument_id must be a string.")

        key = instrument_id.strip().upper()

        try:
            return self._instruments.pop(key)
        except KeyError:
            raise KeyError(f"Instrument not found: {key}") from None

    def list_all(self) -> list[Instrument]:
        """Return all instruments in deterministic identifier order."""
        return [
            self._instruments[key]
            for key in sorted(self._instruments)
        ]

    def filter_by_asset_class(
        self, asset_class: AssetClass
    ) -> list[Instrument]:
        """Return instruments belonging to an asset class."""
        if not isinstance(asset_class, AssetClass):
            raise ValueError("asset_class must be an AssetClass value.")

        return [
            instrument
            for instrument in self.list_all()
            if instrument.asset_class == asset_class
        ]

    def filter_by_venue(self, venue: str) -> list[Instrument]:
        """Return instruments listed or traded on a venue."""
        if not isinstance(venue, str) or not venue.strip():
            raise ValueError("venue must be a non-empty string.")

        normalized = venue.strip().upper()

        return [
            instrument
            for instrument in self.list_all()
            if instrument.venue == normalized
        ]

    def filter_by_currency(self, currency: str) -> list[Instrument]:
        """Return instruments using a currency as base or quote."""
        if not isinstance(currency, str) or not currency.strip():
            raise ValueError("currency must be a non-empty string.")

        normalized = currency.strip().upper()

        return [
            instrument
            for instrument in self.list_all()
            if (
                instrument.quote_currency == normalized
                or instrument.base_currency == normalized
            )
        ]

    def __len__(self) -> int:
        return len(self._instruments)

    def __contains__(self, instrument_id: str) -> bool:
        if not isinstance(instrument_id, str):
            return False

        return instrument_id.strip().upper() in self._instruments
