from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LoyaltyProgram, Organization, OrganizationLocation, PartnerCampaign, Reward


class DiscoveryService:
    def __init__(self, db: Session):
        self.db = db

    def participating_companies(self) -> list[dict]:
        rows = self.db.execute(
            select(Organization, LoyaltyProgram)
            .join(LoyaltyProgram, LoyaltyProgram.organization_id == Organization.id)
            .where(LoyaltyProgram.visible_in_wallet.is_(True), LoyaltyProgram.status == "active")
        ).all()
        items = []
        for organization, program in rows:
            locations = self.db.scalars(select(OrganizationLocation).where(OrganizationLocation.organization_id == organization.id)).all()
            rewards = self.db.scalars(select(Reward).where(Reward.loyalty_program_id == program.id, Reward.active.is_(True))).all()
            partner_campaigns = self.db.scalars(
                select(PartnerCampaign).where(
                    (
                        (PartnerCampaign.primary_organization_id == organization.id)
                        | (PartnerCampaign.partner_organization_id == organization.id)
                    ),
                    PartnerCampaign.status == "active",
                )
            ).all()
            items.append(
                {
                    "organization_id": organization.id,
                    "organization_name": organization.name,
                    "category": organization.category,
                    "program_id": program.id,
                    "points_name": program.points_name,
                    "locations": [{"id": l.id, "name": l.name, "neighborhood": l.neighborhood, "city": l.city} for l in locations],
                    "rewards": [{"id": r.id, "title": r.title, "points_cost": r.points_cost} for r in rewards],
                    "partner_campaigns": [
                        {
                            "id": campaign.id,
                            "title": campaign.title,
                            "description": campaign.description,
                            "primary_organization_id": campaign.primary_organization_id,
                            "partner_organization_id": campaign.partner_organization_id,
                        }
                        for campaign in partner_campaigns
                    ],
                }
            )
        return items
