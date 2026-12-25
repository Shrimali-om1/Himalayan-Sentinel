-- Retain historical imported features while exposing only the latest snapshot.
ALTER TABLE infrastructure_assets ADD COLUMN IF NOT EXISTS is_current BOOLEAN NOT NULL DEFAULT TRUE;
CREATE INDEX IF NOT EXISTS infrastructure_assets_current_source_idx
    ON infrastructure_assets(source_id, is_current);
