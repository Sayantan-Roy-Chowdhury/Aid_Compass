# Resource data

The model never owns organization facts; the resource file does. That's why the
navigator can be pointed at any city or program directory without changing the skill.

## Bundled demo data

`assets/data/resources.sample.jsonl` holds 18 **synthetic** Toronto-area organizations
(the domains are `*.example.org` and the phone numbers are 555 numbers).
`assets/data/locations.json` maps Scarborough, Downtown Toronto, North York, Etobicoke,
East Toronto and their aliases to coordinates. Use it for demos and tests only, and say
it's synthetic whenever you show results from it.

## Using your own data

```
python3 scripts/navigator.py validate resources my_city.jsonl      # check first
python3 scripts/navigator.py search --profile $S/profile.json \
    --resources my_city.jsonl --locations my_locations.json
```

One JSON object per line. The full JSON Schema is in
`assets/resource-record.schema.json`.

| Field | Req. | Notes |
|---|---|---|
| `resource_id` | ✓ | Stable, unique |
| `name`, `description` | ✓ | |
| `categories` | ✓ | Need-taxonomy values |
| `delivery_modes` | ✓ | in_person / online / phone / delivery |
| `source_url` | ✓ | Where a person can verify the record |
| `last_verified` | ✓ | ISO date; drives freshness and trust |
| `keywords`, `service_areas` | | Areas ending in `-wide` match every location in `locations.json` |
| `address`, `latitude`, `longitude` | | Coordinates enable distance scoring |
| `cost` | | free / low_cost / paid / unknown |
| `min_age`, `max_age` | | Hard age filter |
| `eligibility_rules`, `documents_required` | | Plain sentences, read by the Eligibility Lens |
| `languages`, `accessibility`, `hours` | | `hours` is a free-form object such as `{"mon": ["16:00-20:00"]}` |
| `contact` | | `{phone, email, website}` |
| `source_kind` | | official / directory / community / demo |
| `capacity_status` | | available / limited / waitlist / unknown |
| `is_demo` | | **Set `false` for real records.** When every record is real, the plan carries a "confirm with each organization" notice instead of the demo notice. |

`locations.json` is optional: `[{"name", "aliases": [], "latitude", "longitude"}]`.
Without it, location matching still works on service-area text, but distance scoring
falls back to a neutral 0.7.

## Production checklist

Real people will act on these plans, so before you swap in real data:

1. Import from official municipal or nonprofit sources, and keep `source_url` and
   `last_verified` accurate.
2. Schedule freshness reviews and dead-link checks, because stale hours are the most
   common failure.
3. Geocode only with consent, and never retain exact home addresses.
4. Add an admin queue for low-confidence or stale records.
5. Store gap analytics encrypted, and use `gap-report --min-count 5` or higher so
   small groups can't be identified.
6. Review the copy for each language you serve, and test accessibility.
