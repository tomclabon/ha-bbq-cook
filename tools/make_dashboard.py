"""Generate dashboard/cook-dashboard.yaml (raw dashboard config). Edit this, not the output."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

MEATS = 6
PROBES = 6
_args = argparse.ArgumentParser(description=__doc__)
_args.add_argument("--cook", default="cook", help="entity prefix of the BBQ Cook device (its name, slugified)")
_args.add_argument("--thermometer", default="kitchen_meat_probes", help="entity prefix of the thermometer device")
ARGS = _args.parse_args()
THERMOMETER = ARGS.thermometer

TEMPLATES = r"""
decluttering_templates:
  cook_probe_line:
    # Per-probe readings, only when a group has more than one probe. [[group]] = pit | meat_N
    card:
      type: markdown
      text_only: true
      content: >-
        {%- set probes = state_attr('sensor.cook_[[group]]_temperature', 'probes') or [] -%}
        {%- if probes | count > 1 -%}
        {%- for p in probes -%}
        {{ states('text.cook_probe_' ~ p ~ '_label') or 'Probe ' ~ p }}
        {{ states('sensor.THERMOMETER_probe_' ~ p, rounded=True, with_unit=True) }}
        {{- ' · ' if not loop.last }}
        {%- endfor -%}
        {%- endif -%}

  cook_meat:
    card:
      type: vertical-stack
      cards:
        - type: markdown
          text_only: true
          content: "## {{ states('text.cook_meat_[[meat]]_name') or 'Meat [[meat]]' }}"
        - type: custom:config-template-card
          entities:
            - number.cook_meat_[[meat]]_target
            - datetime.cook_meat_[[meat]]_cook_start
            - select.cook_meat_[[meat]]_stage
            - sensor.cook_meat_[[meat]]_status
          variables:
            TARGET: parseFloat(states['number.cook_meat_[[meat]]_target'].state)
            BEHIND: >-
              (() => { const s = Date.parse(states['datetime.cook_meat_[[meat]]_cook_start'].state);
              return isNaN(s) ? 120 : Math.max(30, Math.ceil((Date.now() - s) / 60000)); })()
            AHEAD: >-
              (() => { const e = Date.parse(states['sensor.cook_meat_[[meat]]_eta'].state);
              return isNaN(e) ? 30 : Math.min(600, Math.max(30, Math.ceil((e - Date.now()) / 60000) + 30)); })()
          card:
            type: custom:apexcharts-card
            graph_span: ${(BEHIND + AHEAD) + 'min'}
            span:
              offset: ${'+' + AHEAD + 'min'}
            update_interval: 1min
            header:
              show: true
              show_states: true
              colorize_states: true
              floating: true
            now:
              show: true
              color: red
            apex_config:
              legend:
                show: false
              grid:
                show: false
            yaxis:
              - show: false
            experimental:
              color_threshold: true
            series:
              - entity: sensor.cook_meat_[[meat]]_temperature
                name: Meat
                type: area
                stroke_width: 2
                opacity: 0.2
                extend_to: now
                group_by:
                  func: avg
                  duration: 2min
                show:
                  in_header: true
                  name_in_header: false
                  header_color_threshold: true
                  extremas: true
                color_threshold:
                  - value: 0
                    color: "#03A9F4"
                  - value: ${TARGET - 20}
                    color: "#03A9F4"
                  - value: ${TARGET - 10}
                    color: "#FFA600"
                  - value: ${TARGET}
                    color: "#4CAF50"
              - entity: sensor.cook_meat_[[meat]]_eta
                name: Forecast
                color: "#9E9E9E"
                stroke_width: 2
                stroke_dash: 4
                show:
                  in_header: false
                data_generator: return entity.attributes.forecast || [];
              - entity: number.cook_meat_[[meat]]_target
                name: Target
                color: "#4CAF50"
                stroke_width: 1
                extend_to: end
                show:
                  in_header: false
        - type: custom:decluttering-card
          template: cook_probe_line
          variables:
            - group: meat_[[meat]]
        - type: grid
          columns: 2
          square: false
          cards:
            - type: tile
              entity: sensor.cook_meat_[[meat]]_status
              name: Status
            - type: tile
              entity: sensor.cook_meat_[[meat]]_eta
              name: Ready
            - type: tile
              entity: sensor.cook_meat_[[meat]]_rate
              name: Rate
            - type: tile
              entity: datetime.cook_meat_[[meat]]_cook_start
              name: Started
        - type: tile
          entity: select.cook_meat_[[meat]]_stage
          name: Stage
          features:
            - type: select-options

  cook_pit:
    card:
      type: vertical-stack
      cards:
        - type: markdown
          text_only: true
          content: "## Pit"
        - type: custom:config-template-card
          entities:
            - number.cook_pit_low
            - number.cook_pit_high
            - binary_sensor.cook_in_progress
          variables:
            LOW: parseFloat(states['number.cook_pit_low'].state)
            HIGH: parseFloat(states['number.cook_pit_high'].state)
            BEHIND: >-
              (() => { const a = states['binary_sensor.cook_in_progress'].attributes.cook_start;
              const s = a ? Date.parse(a) : NaN;
              return isNaN(s) ? 180 : Math.max(60, Math.ceil((Date.now() - s) / 60000)); })()
          card:
            type: custom:apexcharts-card
            graph_span: ${BEHIND + 'min'}
            update_interval: 1min
            header:
              show: true
              show_states: true
              colorize_states: true
              floating: true
            apex_config:
              legend:
                show: false
              grid:
                show: false
            yaxis:
              - show: false
            experimental:
              color_threshold: true
            series:
              - entity: sensor.cook_pit_temperature
                name: Pit
                type: area
                stroke_width: 2
                opacity: 0.2
                extend_to: now
                group_by:
                  func: avg
                  duration: 2min
                show:
                  in_header: true
                  name_in_header: false
                  header_color_threshold: true
                  extremas: true
                color_threshold:
                  - value: 0
                    color: "#03A9F4"
                  - value: ${LOW}
                    color: "#FFA600"
                  - value: ${LOW + 10}
                    color: "#4CAF50"
                  - value: ${HIGH - 10}
                    color: "#FFA600"
                  - value: ${HIGH}
                    color: "#F44336"
              - entity: number.cook_pit_low
                name: Low
                color: "#03A9F4"
                stroke_width: 1
                extend_to: now
                show:
                  in_header: false
              - entity: number.cook_pit_high
                name: High
                color: "#F44336"
                stroke_width: 1
                extend_to: now
                show:
                  in_header: false
        - type: custom:decluttering-card
          template: cook_probe_line
          variables:
            - group: pit
        - type: tile
          entity: sensor.cook_pit_status
          name: Status
""".replace("THERMOMETER", THERMOMETER)


def indent(text: str, n: int) -> str:
    return "\n".join((" " * n + line) if line else line for line in text.splitlines())


def cook_view() -> str:
    sections = [
        """- type: grid
  visibility:
    - condition: state
      entity: sensor.cook_pit_status
      state_not: no_probes
  cards:
    - type: custom:decluttering-card
      template: cook_pit"""
    ]
    for n in range(1, MEATS + 1):
        sections.append(
            f"""- type: grid
  visibility:
    - condition: state
      entity: sensor.cook_meat_{n}_status
      state_not: no_probes
  cards:
    - type: custom:decluttering-card
      template: cook_meat
      variables:
        - meat: {n}"""
        )
    return f"""  - title: Cook
    path: cook
    icon: mdi:grill
    type: sections
    max_columns: 3
    badges:
      - type: entity
        entity: binary_sensor.cook_in_progress
        show_name: false
      - type: entity
        entity: sensor.cook_alerts
        show_name: true
        visibility:
          - condition: state
            entity: sensor.cook_alerts
            state_not: "0"
      - type: entity
        entity: switch.cook_notifications
        show_name: false
        tap_action:
          action: toggle
      - type: entity
        entity: binary_sensor.{THERMOMETER}_connected
        show_name: false
      - type: entity
        entity: select.cook_temperature_unit
        show_name: false
    sections:
{indent(chr(10).join(sections), 6)}"""


def settings_view() -> str:
    meats = "\n".join(
        f"""- type: entities
  title: Meat {n}
  entities:
    - entity: text.cook_meat_{n}_name
      name: Name
    - entity: number.cook_meat_{n}_target
      name: Target
    - entity: select.cook_meat_{n}_stage
      name: Stage
    - entity: datetime.cook_meat_{n}_cook_start
      name: Cook start"""
        for n in range(1, MEATS + 1)
    )
    probes = "\n".join(
        f"""    - type: section
      label: Probe {n}
    - entity: select.cook_probe_{n}_role
      name: Role
    - entity: text.cook_probe_{n}_label
      name: Label"""
        for n in range(1, PROBES + 1)
    )
    sections = f"""- type: grid
  cards:
    - type: heading
      heading: Probes
    - type: entities
      entities:
{indent(probes, 4)}
- type: grid
  cards:
    - type: heading
      heading: Pit and alerts
    - type: entities
      entities:
        - entity: number.cook_pit_low
          name: Pit low
        - entity: number.cook_pit_high
          name: Pit high
        - entity: switch.cook_notifications
          name: Notifications
        - entity: select.cook_temperature_unit
          name: Units
- type: grid
  cards:
    - type: heading
      heading: Meats
{indent(meats, 4)}"""
    return f"""  - title: Settings
    path: settings
    icon: mdi:cog
    type: sections
    max_columns: 3
    sections:
{indent(sections, 6)}"""


def with_cook_prefix(text: str) -> str:
    return re.sub(r"\b(sensor|binary_sensor|select|text|number|datetime|switch)\.cook_", rf"\1.{ARGS.cook}_", text)


out = Path(__file__).resolve().parents[1] / "dashboard" / "cook-dashboard.yaml"
out.write_text(with_cook_prefix(
    "# Generated by tools/make_dashboard.py. Paste into: dashboard -> ⋮ -> Edit -> ⋮ -> Raw configuration editor\n"
    "# Needs HACS frontend: apexcharts-card, config-template-card, decluttering-card\n"
    + TEMPLATES.strip("\n")
    + "\n\nviews:\n"
    + cook_view()
    + "\n"
    + settings_view()
    + "\n"
))
print(out)
