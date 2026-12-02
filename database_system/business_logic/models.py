from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    Enum,
    ForeignKeyConstraint,
    UniqueConstraint,
    TypeDecorator,
    BigInteger,
    Index,
    CheckConstraint,
    text,
    event,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from datetime import datetime
import enum

Base = declarative_base()

class SourceType(enum.Enum):
    AUTO = 'auto'
    QA = 'qa'
    MANUAL = 'manual'

class DifficultyLevel(enum.Enum):
    EASY = 'easy'
    HARD = 'hard'

class TokenType(enum.Enum):
    TEXT = 'text'
    PUNCTUATION = 'punctuation'
    SPACE = 'space'

class AskedTokenType(enum.Enum):
    TOKEN = 'token'      # 标记的是单词（需要 sentence_token_id）
    SENTENCE = 'sentence'  # 标记的是句子（sentence_token_id 可为空）

class LearnStatus(enum.Enum):
    """学习状态枚举"""
    NOT_MASTERED = 'not_mastered'  # 未掌握
    MASTERED = 'mastered'  # 已掌握


class EnumType(TypeDecorator):
    """自定义枚举类型，用于 SQLite 兼容性"""
    impl = String
    cache_ok = True
    
    def __init__(self, enum_class, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.enum_class = enum_class
    
    def process_bind_param(self, value, dialect):
        """将枚举对象转换为字符串存储"""
        if value is None:
            return None
        if isinstance(value, enum.Enum):
            return value.value
        return str(value)
    
    def process_result_value(self, value, dialect):
        """将字符串值转换回枚举对象"""
        if value is None:
            return None
        if isinstance(value, self.enum_class):
            return value
        # 尝试通过值查找枚举
        for enum_item in self.enum_class:
            if enum_item.value == value:
                return enum_item
        # 如果找不到，尝试通过名称查找
        try:
            return self.enum_class[value]
        except KeyError:
            # 如果都找不到，返回默认值
            return list(self.enum_class)[0] if self.enum_class else None

class VocabExpression(Base):
    __tablename__ = 'vocab_expressions'

    vocab_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    vocab_body = Column(String(255), nullable=False)
    explanation = Column(Text, nullable=False)
    language = Column(String(50), nullable=True)  # 语言：中文、英文、德文
    source = Column(EnumType(SourceType, length=50), default=SourceType.AUTO, nullable=False)
    is_starred = Column(Boolean, default=False, nullable=False)
    learn_status = Column(EnumType(LearnStatus, length=50), default=LearnStatus.NOT_MASTERED, nullable=False)  # 学习状态：未掌握/已掌握
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        UniqueConstraint('user_id', 'vocab_body', name='uq_user_vocab_body'),
    )

    examples = relationship('VocabExpressionExample', back_populates='vocab', cascade='all, delete-orphan')
    tokens = relationship('Token', back_populates='linked_vocab')
    owner = relationship('User', backref='vocab_expressions')

class GrammarRule(Base):
    __tablename__ = 'grammar_rules'

    rule_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    rule_name = Column(String(255), nullable=False)
    rule_summary = Column(Text, nullable=False)
    language = Column(String(50), nullable=True)  # 语言：中文、英文、德文
    # 展示用名称（可选，保留 rule_name 作为主键/唯一约束的一部分）
    display_name = Column(String(255), nullable=True)
    # 规范化语法分类信息（全部可空，逐步填充）
    canonical_category = Column(String(255), nullable=True)
    canonical_subtype = Column(String(255), nullable=True)
    canonical_function = Column(String(255), nullable=True)
    canonical_key = Column(String(255), nullable=True)
    source = Column(EnumType(SourceType, length=50), default=SourceType.AUTO, nullable=False)
    is_starred = Column(Boolean, default=False, nullable=False)
    learn_status = Column(EnumType(LearnStatus, length=50), default=LearnStatus.NOT_MASTERED, nullable=False)  # 学习状态：未掌握/已掌握
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        UniqueConstraint('user_id', 'rule_name', name='uq_user_rule_name'),
    )

    examples = relationship('GrammarExample', back_populates='grammar_rule', cascade='all, delete-orphan')
    owner = relationship('User', backref='grammar_rules')

class OriginalText(Base):
    __tablename__ = 'original_texts'

    text_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    text_title = Column(String(500), nullable=False)
    language = Column(String(50), nullable=True)  # 语言：中文、英文、德文
    difficulty = Column(String(32), nullable=True)  # 文章难度：beginner / intermediate / advanced
    exam_content = Column(String(64), nullable=True)  # 考试/测评标签：toefl, hsk, jlpt 等
    processing_status = Column(String(50), default='completed', nullable=False)  # 处理状态：processing（处理中）、completed（已完成）、failed（失败）
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    sentences = relationship('Sentence', back_populates='text', cascade='all, delete-orphan')
    segment_tasks = relationship('ArticleSegmentTask', back_populates='text', cascade='all, delete-orphan')
    owner = relationship('User', backref='original_texts')


class ArticleSegmentTask(Base):
    """
    文章分页任务：
    - 一页对应一个 segment（page_index 从 1 开始）
    - status: processing / completed / failed
    - 通过 sentence_id 区间标记该页句子范围
    """
    __tablename__ = 'article_segment_tasks'

    id = Column(Integer, primary_key=True, autoincrement=True)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    page_index = Column(Integer, nullable=False)
    status = Column(String(32), default='processing', nullable=False)
    sentence_start_id = Column(Integer, nullable=True)
    sentence_end_id = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    __table_args__ = (
        UniqueConstraint('text_id', 'page_index', name='uq_article_segment_task_text_page'),
        Index('idx_article_segment_task_text_status', 'text_id', 'status'),
    )

    text = relationship('OriginalText', back_populates='segment_tasks')
    owner = relationship('User', backref='article_segment_tasks')

class Sentence(Base):
    __tablename__ = 'sentences'

    id = Column(Integer, primary_key=True, autoincrement=True)
    sentence_id = Column(Integer, nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_body = Column(Text, nullable=False)
    sentence_difficulty_level = Column(EnumType(DifficultyLevel, length=50))
    grammar_annotations = Column(JSON)
    vocab_annotations = Column(JSON)
    paragraph_id = Column(Integer, nullable=True)  # 段落ID，用于分段显示
    is_new_paragraph = Column(Boolean, default=False, nullable=True)  # 是否是新段落的开始
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    __table_args__ = (
        UniqueConstraint('text_id', 'sentence_id', name='uq_sentence_text_sentence'),
    )

    text = relationship('OriginalText', back_populates='sentences')
    tokens = relationship('Token', back_populates='sentence', cascade='all, delete-orphan')
    word_tokens = relationship('WordToken', back_populates='sentence', cascade='all, delete-orphan')  # 仅用于非空格语言

class VocabExpressionExample(Base):
    __tablename__ = 'vocab_expression_examples'

    example_id = Column(Integer, primary_key=True, autoincrement=True)
    vocab_id = Column(Integer, ForeignKey('vocab_expressions.vocab_id', ondelete='CASCADE'), nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    context_explanation = Column(Text)
    token_indices = Column(JSON)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    vocab = relationship('VocabExpression', back_populates='examples')

class GrammarExample(Base):
    __tablename__ = 'grammar_examples'

    example_id = Column(Integer, primary_key=True, autoincrement=True)
    rule_id = Column(Integer, ForeignKey('grammar_rules.rule_id', ondelete='CASCADE'), nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    explanation_context = Column(Text)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    grammar_rule = relationship('GrammarRule', back_populates='examples')

class Token(Base):
    __tablename__ = 'tokens'

    token_id = Column(Integer, primary_key=True, autoincrement=True)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    token_body = Column(String(255), nullable=False)
    token_type = Column(EnumType(TokenType, length=50), nullable=False)
    difficulty_level = Column(EnumType(DifficultyLevel, length=50))
    global_token_id = Column(Integer)
    sentence_token_id = Column(Integer)
    pos_tag = Column(String(50))
    lemma = Column(String(255))
    is_grammar_marker = Column(Boolean, default=False, nullable=False)
    linked_vocab_id = Column(Integer, ForeignKey('vocab_expressions.vocab_id', ondelete='SET NULL'))
    word_token_id = Column(Integer, ForeignKey('word_tokens.word_token_id', ondelete='SET NULL'), nullable=True)  # 仅用于非空格语言：指向所属的 WordToken
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ['text_id', 'sentence_id'],
            ['sentences.text_id', 'sentences.sentence_id'],
            ondelete='CASCADE'
        ),
    )

    sentence = relationship('Sentence', back_populates='tokens')
    linked_vocab = relationship('VocabExpression', back_populates='tokens')
    word_token = relationship('WordToken', back_populates='char_tokens', foreign_keys=[word_token_id])


class WordToken(Base):
    """
    词级别 Token（仅用于非空格语言：中文、日文等）
    
    用途：
    - 用于 vocab 功能的语义分析
    - 通过分词库生成（如 jieba、mecab 等）
    - 与 char token（Token）建立映射关系
    """
    __tablename__ = 'word_tokens'

    word_token_id = Column(Integer, primary_key=True, autoincrement=True)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    word_body = Column(String(255), nullable=False)  # 分词后的词，如 "喜欢"
    token_ids = Column(JSON, nullable=False)  # 由哪些 char token 的 sentence_token_id 组成，如 [2, 3]
    pos_tag = Column(String(50), nullable=True)  # 词性标注
    lemma = Column(String(255), nullable=True)  # 词形还原
    linked_vocab_id = Column(Integer, ForeignKey('vocab_expressions.vocab_id', ondelete='SET NULL'), nullable=True)  # 指向词汇表中的词汇解释
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ['text_id', 'sentence_id'],
            ['sentences.text_id', 'sentences.sentence_id'],
            ondelete='CASCADE'
        ),
        UniqueConstraint('text_id', 'sentence_id', 'word_token_id', name='uq_word_token_text_sentence_word'),
    )

    sentence = relationship('Sentence', back_populates='word_tokens')
    linked_vocab = relationship('VocabExpression', backref='word_tokens')
    char_tokens = relationship('Token', back_populates='word_token', foreign_keys='Token.word_token_id')


class AskedToken(Base):
    __tablename__ = 'asked_tokens'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    sentence_token_id = Column(Integer, nullable=True)  # 改为可空：当 type='sentence' 时可以为空
    type = Column(EnumType(AskedTokenType, length=50), default=AskedTokenType.TOKEN, nullable=False)  # 新增：标记类型
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ['text_id', 'sentence_id'],
            ['sentences.text_id', 'sentences.sentence_id'],
            ondelete='CASCADE'
        ),
        # 修改唯一约束：对于 sentence 类型，sentence_token_id 可以为 NULL
        # SQLite 中 NULL != NULL，所以同一句子可以有多个 NULL 的 sentence_token_id
        # 我们需要确保：对于 token 类型，同一用户的同一 token 只能标记一次
        # 对于 sentence 类型，同一用户的同一句子只能标记一次（但 sentence_token_id 为 NULL）
        UniqueConstraint('user_id', 'text_id', 'sentence_id', 'sentence_token_id', 'type', name='uq_asked_token_user_text_sentence_token_type')
    )

class VocabNotation(Base):
    __tablename__ = 'vocab_notations'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    token_id = Column(Integer, nullable=False)  # sentence_token_id（保持向后兼容）
    word_token_id = Column(Integer, ForeignKey('word_tokens.word_token_id', ondelete='SET NULL'), nullable=True)  # 新增：用于非空格语言的 word token 级别标注
    vocab_id = Column(Integer, ForeignKey('vocab_expressions.vocab_id', ondelete='CASCADE'))
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    
    __table_args__ = (
        ForeignKeyConstraint(
            ['text_id', 'sentence_id'],
            ['sentences.text_id', 'sentences.sentence_id'],
            ondelete='CASCADE'
        ),
        UniqueConstraint('user_id', 'text_id', 'sentence_id', 'token_id', name='uq_vocab_notation')
    )
    
    # 关系
    vocab = relationship('VocabExpression', backref='notations')
    text = relationship('OriginalText', backref='vocab_notations')
    word_token = relationship('WordToken', backref='vocab_notations')  # 新增：关联到 WordToken

class GrammarNotation(Base):
    __tablename__ = 'grammar_notations'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, nullable=False)
    grammar_id = Column(Integer, ForeignKey('grammar_rules.rule_id', ondelete='CASCADE'))
    marked_token_ids = Column(JSON, nullable=False, default=[])
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    
    __table_args__ = (
        ForeignKeyConstraint(
            ['text_id', 'sentence_id'],
            ['sentences.text_id', 'sentences.sentence_id'],
            ondelete='CASCADE'
        ),
        # 🔧 修复：将 grammar_id 加入唯一约束，支持同一句子有多个不同的语法知识点
        UniqueConstraint('user_id', 'text_id', 'sentence_id', 'grammar_id', name='uq_grammar_notation')
    )
    
    # 关系
    grammar_rule = relationship('GrammarRule', backref='notations')
    text = relationship('OriginalText', backref='grammar_notations')

class UserArticleAccess(Base):
    """用户文章访问记录（用于记录最后打开时间，支持跨设备排序）"""
    __tablename__ = 'user_article_access'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), nullable=False, index=True)
    last_opened_at = Column(DateTime, default=datetime.now, nullable=False)  # 最后打开时间
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)
    
    __table_args__ = (
        UniqueConstraint('user_id', 'text_id', name='uq_user_article_access'),
    )
    
    # 关联关系
    user = relationship('User', backref='article_accesses')
    text = relationship('OriginalText', backref='user_accesses')


class User(Base):
    __tablename__ = 'users'
    
    user_id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    password_hash = Column(String(255), nullable=False)  # 存储哈希后的密码
    email = Column(String(255), nullable=True, unique=True, index=True)  # 邮箱（唯一性约束）
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # 角色：'admin' | 'user'，用于区分管理员和普通用户
    role = Column(String(32), nullable=False, default='user')
    # 当前可用 token 余额（使用 BigInteger 以避免后续累计溢出）
    token_balance = Column(BigInteger, nullable=False, default=0)
    # 订阅计划：'free' | 'pro'
    plan = Column(String(16), nullable=False, default='free')
    # Paddle Billing 客户 / 订阅 ID（webhook 写入）
    paddle_customer_id = Column(String(64), nullable=True, index=True)
    paddle_subscription_id = Column(String(64), nullable=True, index=True)
    # 最近一次 token 变动时间（用于排查和前端展示，可为空）
    token_updated_at = Column(DateTime, nullable=True)
    # UI 语言偏好（跨设备记忆）：'zh' | 'en' 等
    ui_language = Column(String(16), nullable=True)
    # 当前正在学习的内容语言（代码）：'zh' | 'en' | 'de' 等
    content_language = Column(String(16), nullable=True)
    # 用户已添加的内容语言列表（JSON 数组，存语言代码）
    languages_list = Column(JSON, nullable=True)
    
    # 关联关系
    asked_tokens = relationship('AskedToken', backref='user', cascade='all, delete-orphan')
    vocab_notations = relationship('VocabNotation', backref='user', cascade='all, delete-orphan')
    grammar_notations = relationship('GrammarNotation', backref='user', cascade='all, delete-orphan')

    __table_args__ = (
        # 方便按角色筛选用户（例如统计 admin / user）
        Index('idx_users_role', 'role'),
    )


class MagicLinkToken(Base):
    """
    一次性邮箱登录令牌：仅存哈希；明文仅在邮件发送时出现一次。
    与 InviteCode / 余额无关，仅用于建立身份。
    """
    __tablename__ = "magic_link_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)


class AuthSession(Base):
    """
    已登录会话：请求侧携带的 opaque token 的哈希与本表匹配且未撤销、未过期即视为已认证。
    通过 user_id 关联 User；不参与邀请码与扣费逻辑。
    """
    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_token_hash = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    user = relationship("User", foreign_keys=[user_id])

    __table_args__ = (Index("idx_auth_sessions_user_active", "user_id", "expires_at"),)


class InviteCode(Base):
    """
    一次性邀请码表：
    - 每条记录代表一个邀请码
    - 固定发放 token_grant（当前设计为 1,000,000）
    - 只能被兑换一次（单用户生效）
    """
    __tablename__ = 'invite_codes'

    id = Column(Integer, primary_key=True, autoincrement=True)
    # 邀请码文本（建议在业务层统一转为大写再存储，以实现大小写不敏感）
    code = Column(String(64), nullable=False, unique=True)
    # 本次邀请码可发放的 token 数量（默认 1,000,000）
    token_grant = Column(BigInteger, nullable=False, default=1000000)
    # 状态：active | disabled | redeemed | expired
    status = Column(String(16), nullable=False, default='active')
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # 过期时间（可选）
    expires_at = Column(DateTime, nullable=True)
    # 被哪个用户兑换（单用户生效的关键字段）
    redeemed_by_user_id = Column(Integer, ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True, index=True)
    redeemed_at = Column(DateTime, nullable=True)
    # 备注：批次、渠道等
    note = Column(String(255), nullable=True)

    redeemed_by_user = relationship('User', backref='redeemed_invite_codes', foreign_keys=[redeemed_by_user_id])

    __table_args__ = (
        # 便于按状态筛选未使用/已使用邀请码
        Index('idx_invite_codes_status', 'status'),
    )


class TokenLedger(Base):
    """
    Token 账本表：
    - 记录所有 token 变动（正数发放，负数消耗）
    - 可用于审计与余额回算
    """
    __tablename__ = 'token_ledger'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    # 本次变动值：+1000000（邀请码发放）、-1（一次 AI 调用）等
    delta = Column(BigInteger, nullable=False)
    # 变动原因：invite_grant / ai_usage / admin_adjust / refund 等
    reason = Column(String(32), nullable=False)
    # 参考类型与 ID（如 invite_code / request）
    ref_type = Column(String(32), nullable=True)
    ref_id = Column(String(128), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    # 幂等键：防止网络重试导致重复扣费/发放（可选）
    idempotency_key = Column(String(128), unique=True, nullable=True)

    user = relationship('User', backref='token_ledger_entries')

    __table_args__ = (
        Index('idx_token_ledger_user_time', 'user_id', 'created_at'),
    )


class TokenLog(Base):
    """
    Token 使用日志表：
    - 记录每次 DeepSeek API 调用的真实 token 使用量
    - 用于统计用户累计使用量和调试成本异常
    """
    __tablename__ = 'token_logs'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    # 本次 API 调用使用的 token 数量（从 response.usage.total_tokens 获取）
    total_tokens = Column(Integer, nullable=False)
    # Prompt tokens（用于详细记录）
    prompt_tokens = Column(Integer, nullable=False)
    # Completion tokens（用于详细记录）
    completion_tokens = Column(Integer, nullable=False)
    # 使用的模型名称（如 "deepseek-chat"）
    model_name = Column(String(64), nullable=False)
    # 调用的 SubAssistant 名称（如 "AnswerQuestionAssistant", "CheckIfGrammarRelevantAssistant" 等）
    assistant_name = Column(String(128), nullable=True)
    # 记录创建时间
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    user = relationship('User', backref='token_logs')

    __table_args__ = (
        # 方便按用户和时间查询
        Index('idx_token_logs_user_time', 'user_id', 'created_at'),
    )


class PaddleWebhookEvent(Base):
    """
    Paddle webhook 幂等记录：同一 event_id 只处理一次，防止重复加积分。
    """
    __tablename__ = 'paddle_webhook_events'

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(128), unique=True, nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True, index=True)
    transaction_id = Column(String(64), nullable=True, index=True)
    price_id = Column(String(64), nullable=True)
    credits_granted = Column(Integer, nullable=False, default=0)
    processed_at = Column(DateTime, default=datetime.now, nullable=False)

    user = relationship('User', backref='paddle_webhook_events')

    __table_args__ = (
        Index('idx_paddle_events_user_time', 'user_id', 'processed_at'),
    )


def create_database_engine(database_url: str):
    return create_engine(database_url, echo=False, future=True)


def create_session(engine):
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return Session()


def init_database(engine):
    Base.metadata.create_all(engine)
    print("数据库表创建完成")

# Analyze-text extension tables: additive migration, independent of legacy knowledge ownership.
class ReadingArticle(Base):
    __tablename__ = 'reading_articles'
    text_id = Column(Integer, ForeignKey('original_texts.text_id', ondelete='CASCADE'), primary_key=True)
    visibility = Column(String(16), nullable=False, default='private', index=True)
    raw_text = Column(Text, nullable=False)
    level = Column(String(16), nullable=False)


class ReadingArticleKey(Base):
    """One canonical article per owner/content, including concurrent submissions."""
    __tablename__ = 'reading_article_keys'
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    content_hash = Column(String(64), primary_key=True)
    text_id = Column(Integer, ForeignKey('reading_articles.text_id', ondelete='CASCADE'), nullable=False)


class ReadingAnalysis(Base):
    __tablename__ = 'reading_analyses'
    id = Column(Integer, primary_key=True)
    text_id = Column(Integer, ForeignKey('reading_articles.text_id', ondelete='CASCADE'), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey('users.user_id'), nullable=False)
    request_key = Column(String(128), nullable=False)
    status = Column(String(16), nullable=False, default='processing')
    result_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint('user_id', 'request_key', name='uq_reading_request'),)


class ReadingUploadDay(Base):
    """One account-wide daily upload slot, independent of credits and languages."""
    __tablename__ = 'reading_upload_days'
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    day = Column(String(10), primary_key=True)
    analysis_id = Column(Integer, ForeignKey('reading_analyses.id', ondelete='SET NULL'), nullable=True)
    attempt_key = Column(String(128), nullable=True)
    status = Column(String(16), nullable=False, default='processing')
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint("status IN ('processing','completed','released')", name='ck_reading_upload_status'),)


class ReadingPreparation(Base):
    __tablename__ = 'reading_preparations'
    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    source_hash = Column(String(64), nullable=False)
    language = Column(String(16), nullable=False)
    reading_mode = Column(String(16), nullable=False)
    version = Column(Integer, nullable=False)
    plan = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    __table_args__ = (UniqueConstraint('user_id', 'source_hash', 'language', 'reading_mode', 'version', name='uq_reading_preparation'),)


class ArticleKnowledgePoint(Base):
    __tablename__ = 'article_knowledge_points'
    id = Column(Integer, primary_key=True)
    text_id = Column(Integer, ForeignKey('reading_articles.text_id', ondelete='CASCADE'), nullable=False, index=True)
    kind = Column(String(16), nullable=False)
    canonical_key = Column(String(500), nullable=False)
    payload = Column(JSON, nullable=False)
    position = Column(Integer, nullable=False)


class ArticleKnowledgeExample(Base):
    __tablename__ = 'article_knowledge_examples'
    id = Column(Integer, primary_key=True)
    knowledge_point_id = Column(Integer, ForeignKey('article_knowledge_points.id', ondelete='CASCADE'), nullable=False, index=True)
    sentence_id = Column(Integer, ForeignKey('sentences.id', ondelete='CASCADE'), nullable=False)
    payload = Column(JSON, nullable=False)


class UserKnowledgeProgress(Base):
    __tablename__ = 'user_knowledge_progress'
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    knowledge_point_id = Column(Integer, ForeignKey('article_knowledge_points.id', ondelete='CASCADE'), primary_key=True)
    status = Column(String(16), nullable=False, default='not_mastered')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)
    mastered_at = Column(DateTime, nullable=True)


class UserReadingStudy(Base):
    __tablename__ = 'user_reading_studies'
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    text_id = Column(Integer, ForeignKey('reading_articles.text_id', ondelete='CASCADE'), primary_key=True)
    status = Column(String(16), nullable=False, default='in_progress')
    checkpoint = Column(JSON, nullable=True)
    revision = Column(Integer, nullable=False, default=0)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)


class ReadingQuestionSet(Base):
    __tablename__ = 'reading_question_sets'
    id = Column(Integer, primary_key=True)
    analysis_id = Column(Integer, ForeignKey('reading_analyses.id', ondelete='CASCADE'), nullable=False)
    ui_language = Column(String(64), nullable=False, default='English')
    generation_version = Column(Integer, nullable=False, default=1)
    status = Column(String(16), nullable=False, default='pending')
    lease_token = Column(String(36), nullable=True)
    error_message = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.now, nullable=False)
    __table_args__ = (UniqueConstraint('analysis_id', 'ui_language', 'generation_version', name='uq_reading_question_set'),)


class ReadingQuestion(Base):
    __tablename__ = 'reading_questions'
    id = Column(Integer, primary_key=True)
    question_set_id = Column(Integer, ForeignKey('reading_question_sets.id', ondelete='CASCADE'), nullable=False)
    knowledge_point_id = Column(Integer, ForeignKey('article_knowledge_points.id', ondelete='CASCADE'), nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)
    __table_args__ = (UniqueConstraint('question_set_id', 'knowledge_point_id', name='uq_reading_question_point'),)


# Daily review uses additive tables. Article IDs, old mastery, and checkpoints
# deliberately remain independent of the user's shared memory state.
class KnowledgeEntity(Base):
    __tablename__ = 'knowledge_entities'
    id = Column(Integer, primary_key=True)
    identity_hash = Column(String(64), nullable=False, unique=True)
    identity = Column(Text, nullable=False)
    kind = Column(String(16), nullable=False)
    language = Column(String(64), nullable=False)
    title = Column(Text, nullable=False)
    __table_args__ = (CheckConstraint("kind IN ('grammar', 'vocabulary')", name='ck_entity_kind'),)


class KnowledgePointEntity(Base):
    __tablename__ = 'knowledge_point_entities'
    knowledge_point_id = Column(Integer, ForeignKey('article_knowledge_points.id', ondelete='CASCADE'), primary_key=True)
    knowledge_entity_id = Column(Integer, ForeignKey('knowledge_entities.id'), nullable=False, index=True)


class KnowledgeOccurrence(Base):
    __tablename__ = 'knowledge_occurrences'
    id = Column(Integer, primary_key=True)
    knowledge_entity_id = Column(Integer, ForeignKey('knowledge_entities.id'), nullable=False, index=True)
    knowledge_point_id = Column(Integer, ForeignKey('article_knowledge_points.id', ondelete='CASCADE'), nullable=False)
    sentence_id = Column(Integer, ForeignKey('sentences.id', ondelete='CASCADE'), nullable=False)
    # Ranges and incremental context belong to this article/sentence only.
    payload = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('knowledge_point_id', 'sentence_id', name='uq_knowledge_occurrence'),)


class UserKnowledgeState(Base):
    __tablename__ = 'user_knowledge_states'
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    knowledge_entity_id = Column(Integer, ForeignKey('knowledge_entities.id'), primary_key=True)
    review_state = Column(String(16), nullable=False, default='new')
    first_seen_at = Column(DateTime(timezone=True), nullable=False)
    last_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    next_review_at = Column(DateTime(timezone=True), nullable=False)
    interval_days = Column(Integer, nullable=False, default=1)
    consecutive_successes = Column(Integer, nullable=False, default=0)
    review_count = Column(Integer, nullable=False, default=0)
    lapse_count = Column(Integer, nullable=False, default=0)
    last_rating = Column(String(16), nullable=True)
    is_archived = Column(Boolean, nullable=False, default=False)
    is_excluded = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint("review_state IN ('new','learning','review','relearning')", name='ck_memory_state'),
        CheckConstraint('interval_days BETWEEN 1 AND 90', name='ck_memory_interval'),
        Index('ix_memory_due', 'user_id', 'is_archived', 'is_excluded', 'next_review_at'),
    )


class ReviewSession(Base):
    __tablename__ = 'review_sessions'
    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False, index=True)
    status = Column(String(16), nullable=False, default='in_progress')
    mode = Column(String(16), nullable=False, default='due')
    ui_language = Column(String(64), nullable=False, default='English')
    content_language = Column(String(16), nullable=False, default='de')
    total_count = Column(Integer, nullable=False)
    completed_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        CheckConstraint("status IN ('in_progress','completed')", name='ck_review_session_status'),
        CheckConstraint("mode IN ('due','random')", name='ck_review_session_mode'),
        CheckConstraint('total_count BETWEEN 1 AND 10 AND completed_count BETWEEN 0 AND total_count', name='ck_review_session_counts'),
        Index('uq_review_active_user_language', 'user_id', 'content_language', unique=True,
              sqlite_where=text("status = 'in_progress'"), postgresql_where=text("status = 'in_progress'")),
    )


class ReviewSessionItem(Base):
    __tablename__ = 'review_session_items'
    id = Column(Integer, primary_key=True)
    session_id = Column(String(36), ForeignKey('review_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    knowledge_entity_id = Column(Integer, ForeignKey('knowledge_entities.id'), nullable=False)
    position = Column(Integer, nullable=False)
    status = Column(String(16), nullable=False, default='pending')
    question_snapshot = Column(JSON, nullable=False)
    revealed_at = Column(DateTime(timezone=True), nullable=True)
    rating = Column(String(16), nullable=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        UniqueConstraint('session_id', 'knowledge_entity_id', name='uq_review_session_entity'),
        UniqueConstraint('session_id', 'position', name='uq_review_session_position'),
        CheckConstraint("status IN ('pending','answered')", name='ck_review_item_status'),
        CheckConstraint("rating IS NULL OR rating IN ('forgot','difficult','remembered')", name='ck_review_item_rating'),
    )


class ReviewEvent(Base):
    __tablename__ = 'review_events'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    knowledge_entity_id = Column(Integer, ForeignKey('knowledge_entities.id'), nullable=False)
    source = Column(String(24), nullable=False)
    submission_key = Column(String(128), nullable=False)
    session_id = Column(String(36), ForeignKey('review_sessions.id'), nullable=True)
    session_item_id = Column(Integer, ForeignKey('review_session_items.id'), nullable=True, unique=True)
    question_id = Column(Integer, ForeignKey('reading_questions.id', ondelete='SET NULL'), nullable=True)
    selected_answer = Column(Integer, nullable=True)
    rating = Column(String(16), nullable=False)
    previous_state = Column(String(16), nullable=False)
    new_state = Column(String(16), nullable=False)
    previous_interval = Column(Integer, nullable=False)
    new_interval = Column(Integer, nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    previous_due_at = Column(DateTime(timezone=True), nullable=False)
    next_due_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint('user_id', 'submission_key', name='uq_review_submission'),
        CheckConstraint("source IN ('daily_review','article_review')", name='ck_review_event_source'),
        CheckConstraint("rating IN ('forgot','difficult','remembered')", name='ck_review_event_rating'),
        Index('ix_review_event_history', 'user_id', 'knowledge_entity_id', 'reviewed_at'),
    )


@event.listens_for(ReviewEvent, 'before_update')
def _review_event_is_append_only(mapper, connection, target):
    raise ValueError('Review events are immutable; append a new assessment instead')
