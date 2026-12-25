-- Preserve provenance on each stored asset, including illustrative test data.
ALTER TABLE infrastructure_assets ADD COLUMN IF NOT EXISTS classification TEXT NOT NULL DEFAULT 'unclassified';
ALTER TABLE infrastructure_assets ADD COLUMN IF NOT EXISTS source_label TEXT;
UPDATE infrastructure_assets SET classification = 'real provider data', source_label = 'OpenStreetMap / Overpass'
WHERE classification = 'unclassified' AND source_id = 'osm'
  AND EXISTS (SELECT 1 FROM data_sources WHERE id = 'osm' AND classification = 'real provider data');

-- The exposure query casts to geography to measure distances in metres.
CREATE INDEX IF NOT EXISTS infrastructure_assets_geography_gix
  ON infrastructure_assets USING GIST ((asset_geometry::geography));
