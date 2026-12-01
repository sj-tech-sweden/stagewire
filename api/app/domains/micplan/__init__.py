"""Mic plan: suggest which singer uses which microphone from an Ontime rundown.

The pieces are deliberately split so the risky parts stay pure and unit-testable:

- ``parsing``    turns an Ontime rundown (plus its custom-field definitions) into ``Song`` objects.
- ``solver``     assigns singers to the ticked mics (a graph-colouring problem with pins).
- ``ontime_block`` formats / replaces the tagged ``[Mic: ...]`` block inside the ``Ljud`` field.

Nothing here touches the channel list or Ontime: those writes only happen after the user accepts a
proposal (see ``service``).
"""
