import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Campaign, CampaignTemplate


DEFAULT_TEMPLATES = [
    ("volte_em_7_dias", "Volte em até 7 dias", "Incentiva retorno rápido após uma compra.", "return_campaign", {"return_within_days": 7, "points_reward": 20}),
    ("compre_3_ganhe_1", "Compre 3 e ganhe 1", "Recompensa frequência acumulada.", "streak", {"min_visits": 3}),
    ("pontos_em_dobro_dia_fraco", "Pontos em dobro em dia fraco", "Move demanda para dias de baixo movimento.", "bonus_day", {"multiplier": 2}),
    ("indique_um_amigo", "Indique um amigo", "Premia indicação validada.", "referral", {"points_reward": 30}),
    ("primeira_compra_do_mes", "Primeira compra do mês", "Cria gatilho mensal de retorno.", "mission", {"points_reward": 15}),
    ("cliente_sumido", "Recompensa para cliente sumido", "Reativa clientes sem visita recente.", "return_campaign", {"inactive_days": 30}),
]


class CampaignService:
    def __init__(self, db: Session):
        self.db = db

    def ensure_templates(self) -> None:
        for key, name, description, campaign_type, config in DEFAULT_TEMPLATES:
            exists = self.db.scalar(select(CampaignTemplate).where(CampaignTemplate.key == key))
            if not exists:
                self.db.add(
                    CampaignTemplate(
                        key=key,
                        name=name,
                        description=description,
                        campaign_type=campaign_type,
                        default_config=json.dumps(config),
                    )
                )

    def create_from_template(self, *, program_id: str, template_key: str, name: str | None = None) -> Campaign:
        template = self.db.scalar(select(CampaignTemplate).where(CampaignTemplate.key == template_key, CampaignTemplate.active.is_(True)))
        if template is None:
            raise ValueError("Template de campanha não encontrado.")
        config = json.loads(template.default_config)
        campaign = Campaign(
            loyalty_program_id=program_id,
            name=name or template.name,
            description=template.description,
            campaign_type=template.campaign_type,
            template_key=template.key,
            points_reward=config.get("points_reward"),
            min_visits=config.get("min_visits"),
            return_within_days=config.get("return_within_days"),
            active=True,
        )
        self.db.add(campaign)
        self.db.flush()
        return campaign

