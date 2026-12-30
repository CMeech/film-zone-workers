terraform {
  required_version = "~> 1.13.0"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "5.30.0"
    }
  }

  cloud {
    workspaces {
      name = "filmzone-production"
    }
  }
}

locals {
  account_id       = "f05d50248c0a88acfb74dcbecaddbc03"
  zone_id          = "5f6ea6f0b837fbea0eaa36afbd4d131f"
  hostname         = "app.filmzone.ca"
  name             = "filmzone-production"
  custom_domain_id = "bcd0ff3ab03fb759d48f2c1f7ff4f18c6b9daf21"
}

resource "cloudflare_d1_database" "production" {
  account_id = local.account_id
  name       = local.name

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_bucket" "resources" {
  account_id = local.account_id
  name       = local.name

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_managed_domain" "resources" {
  account_id  = local.account_id
  bucket_name = cloudflare_r2_bucket.resources.name
  enabled     = false
}

import {
  to = cloudflare_workers_custom_domain.app
  id = "${local.account_id}/${local.custom_domain_id}"
}

resource "cloudflare_workers_custom_domain" "app" {
  account_id       = local.account_id
  zone_id          = local.zone_id
  hostname         = local.hostname
  service          = local.name
  enabled          = true
  previews_enabled = false

  lifecycle {
    prevent_destroy = true
  }
}

removed {
  from = cloudflare_dns_record.app

  lifecycle {
    destroy = false
  }
}

removed {
  from = cloudflare_workers_route.app

  lifecycle {
    destroy = false
  }
}

output "d1_database_id" {
  description = "Production DB binding ID for Wrangler."
  value       = cloudflare_d1_database.production.id
}
