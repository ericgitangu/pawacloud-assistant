resource "google_artifact_registry_repository" "pawacloud" {
  location      = var.region
  repository_id = "pawacloud"
  format        = "DOCKER"
  description   = "Container images for PawaCloud Assistant"

  # Delete everything, tagged or not, except what a KEEP policy matches.
  # Dry run until its log is read. Before setting the variable false, run
  # scripts/gcp/pin-live-images.sh so every image Cloud Run uses is tagged.
  cleanup_policy_dry_run = var.cleanup_policy_dry_run

  cleanup_policies {
    id     = "delete-all-but-kept"
    action = "DELETE"
    condition {
      tag_state  = "ANY"
      older_than = "86400s"
    }
  }
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }
  cleanup_policies {
    id     = "keep-live"
    action = "KEEP"
    condition {
      tag_state    = "TAGGED"
      tag_prefixes = ["keep-", "latest"] # cloud_run.tf deploys :latest
    }
  }
}
