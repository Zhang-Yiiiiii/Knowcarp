# 发布与互动帖子（UC-POST-01）—— 用例实现图

> 配合 `docs/帖子用例实现规约.docx` 第 2 节「事件流 – 设计」使用。
> 以下 Mermaid 图分别对应 VOPC 类图、顺序图和协作图。

---

## 2.1 VOPC 类图

参与「发布与互动帖子」用例的类按 Boundary / Control / Entity 分层，图 2-1 展示其静态结构和依赖关系。

```mermaid
classDiagram
    direction TB

    %% ========== Boundary 层 ==========
    class PostsPage {
        +renderFeed()
        +openPublishForm()
        +reportImpression()
    }
    class postsApi {
        +createPost()
        +fetchRecommendations()
        +setPostLiked()
        +fetchPostComments()
        +createPostComment()
        +setPostCommentLiked()
        +deletePost()
        +trackPostEvents()
    }
    class PostActions {
        +onLike()
        +onDelete()
    }
    class PostComments {
        +loadComments()
        +submitComment()
        +toggleReply()
        +onCommentLike()
    }
    class posts_py {
        <<HTTP route>>
        +create_post()
        +get_post()
        +delete_post()
        +like_post()
        +unlike_post()
        +get_comments()
        +create_comment()
        +like_comment()
        +unlike_comment()
        +track_events()
    }
    class recommendations_py {
        <<HTTP route>>
        +get_recommendations()
    }

    %% ========== Control 层 ==========
    class PostStore {
        +create_post()
        +get_post()
        +delete_post()
        +list_posts()
        +list_hot_posts()
        +set_liked()
        +get_comments()
        +create_comment()
        +set_comment_liked()
        +track_events()
        +_ensure_schema()
        +_seed_posts()
    }
    class RecommendationPipeline {
        +recommend()
        +build_online_pipeline()
    }
    class OnlineVectorRecall {
        +recall()
    }
    class OnlinePopularityRecall {
        +recall()
    }
    class WeightedScorer {
        +score()
    }

    %% ========== Entity 层 ==========
    class PostCreateRequest {
        +title: str
        +content: str
        +board: str
    }
    class PostDetailResponse {
        +post_id: str
        +title: str
        +board: str
        +content: str
        +author_name: str
        +author_user_id: str
        +like_count: int
        +comment_count: int
        +liked_by_me: bool
        +created_at: datetime
    }
    class PostInteractionResponse {
        +post_id: str
        +like_count: int
        +comment_count: int
        +liked_by_me: bool
    }
    class PostCommentResponse {
        +comment_id: str
        +post_id: str
        +parent_comment_id: str
        +author_name: str
        +content: str
        +like_count: int
        +liked_by_me: bool
        +reply_count: int
        +replies: list
    }
    class PostCommentInteractionResponse {
        +comment_id: str
        +post_id: str
        +like_count: int
        +liked_by_me: bool
    }
    class PostRecord {
        +post_id: str
        +board: str
        +title: str
        +content: str
        +author_name: str
        +author_user_id: str
        +created_at: datetime
        +like_count: int
    }
    class RecommendationResponse {
        +items: list~RecoItemModel~
    }
    class RecoItemModel {
        +post_id: str
        +title: str
        +board: str
        +reco_score: float
        +reason: str
        +content: str
        +author_name: str
        +like_count: int
        +comment_count: int
        +liked_by_me: bool
    }

    %% ========== 关系 ==========
    PostsPage --> postsApi : 调用
    PostsPage --> PostActions : 组合
    PostsPage --> PostComments : 组合

    postsApi --> posts_py : HTTP POST/GET/DELETE
    postsApi --> recommendations_py : HTTP GET

    posts_py --> PostStore : 委派业务逻辑
    recommendations_py --> RecommendationPipeline : sort=recommended
    recommendations_py --> PostStore : sort=hot/latest

    RecommendationPipeline --> OnlineVectorRecall : 向量召回
    RecommendationPipeline --> OnlinePopularityRecall : 热度兜底
    RecommendationPipeline --> WeightedScorer : 加权排序
    RecommendationPipeline --> PostStore : 读帖子库

    PostStore --> PostRecord : 持久化/读取
    PostStore --> PostDetailResponse : 组装响应
    PostStore --> PostInteractionResponse : 组装响应
    PostStore --> PostCommentResponse : 组装响应
    PostStore --> PostCommentInteractionResponse : 组装响应

    posts_py --> PostCreateRequest : 解析请求体
    posts_py --> PostDetailResponse : 返回
    recommendations_py --> RecommendationResponse : 返回
    RecommendationResponse --> RecoItemModel : 包含
```

**图 2-1** VOPC 类图（参与「发布与互动帖子」用例的 Boundary / Control / Entity 类及其关系）

---

## 2.2 顺序图

图 2-2 按时间顺序描述一次完整的帖子发布→浏览→互动→删除消息流。

```mermaid
sequenceDiagram
    actor User as 学生用户
    participant Page as PostsPage
    participant Api as postsApi
    participant RecoEp as recommendations.py
    participant PostEp as posts.py
    participant Pipeline as RecommendationPipeline
    participant Store as PostStore
    participant DB as SQLite

    %% === 1. 加载信息流 ===
    User->>Page: 进入帖子板块
    Page->>Api: fetchRecommendations(user_id, sort="recommended", limit=10)
    Api->>RecoEp: GET /reco/recommendations
    RecoEp->>Pipeline: recommend(user_id, limit=10)
    Pipeline->>Store: 读取帖子库 & 行为数据
    Store->>DB: SELECT posts, post_events
    DB-->>Store: PostRecord[], behavior data
    Store-->>Pipeline: 候选帖子
    Pipeline->>Pipeline: 召回→排序→重排→截断
    Pipeline-->>RecoEp: RecoItemModel[]
    RecoEp->>Store: 补齐 liked_by_me, comment_count
    Store-->>RecoEp: 实时字段
    RecoEp-->>Api: RecommendationResponse
    Api-->>Page: items[]
    Page->>Page: 渲染信息流
    Page->>Api: trackPostEvents([{post_id, "impression"}])
    Api->>PostEp: POST /posts/events
    PostEp->>Store: track_events()
    Store->>DB: INSERT post_events

    %% === 2. 发布帖子 ===
    User->>Page: 点击"发布提问"
    Page->>Page: 打开发布子界面
    User->>Page: 选择板块 + 填写标题 + 正文
    Page->>Api: createPost(user_id, {title, content, board})
    Api->>PostEp: POST /posts?user_id=...
    PostEp->>PostEp: strip() + 校验长度
    PostEp->>Store: create_post(user_id, title, content, board)
    Store->>DB: INSERT posts
    DB-->>Store: OK
    Store-->>PostEp: PostDetailResponse
    PostEp-->>Api: 201 Created
    Api-->>Page: PostDetailResponse
    PostEp->>Pipeline: 缓存失效
    Page->>Page: 新帖插入信息流顶部

    %% === 3. 点赞 ===
    User->>Page: 点击点赞
    Page->>Api: setPostLiked(post_id, user_id, liked=true)
    Api->>PostEp: POST /posts/{post_id}/like
    PostEp->>Store: set_liked(post_id, user_id)
    Store->>DB: INSERT post_likes (幂等)
    Store->>DB: UPDATE posts.like_count
    Store-->>PostEp: PostInteractionResponse
    PostEp-->>Api: 200 OK
    Api-->>Page: {like_count, liked_by_me: true}
    Page->>Page: 更新点赞数 + 心形图标
    Page->>Api: trackPostEvents([{post_id, "like"}])

    %% === 4. 评论互动 ===
    User->>Page: 展开评论区
    Page->>Api: fetchPostComments(post_id, user_id, sort)
    Api->>PostEp: GET /posts/{post_id}/comments
    PostEp->>Store: get_comments(post_id, user_id, sort)
    Store->>DB: SELECT post_comments (含一层回复)
    DB-->>Store: comments[]
    Store-->>PostEp: PostCommentListResponse
    PostEp-->>Api: 200 OK
    Api-->>Page: {items[], sort}
    Page->>Page: 渲染评论列表

    User->>Page: 发表评论
    Page->>Api: createPostComment(post_id, user_id, {content, parent_comment_id})
    Api->>PostEp: POST /posts/{post_id}/comments
    PostEp->>Store: create_comment(post_id, user_id, content, parent_comment_id)
    Store->>Store: 校验 parent_comment_id 层级
    Store->>DB: INSERT post_comments
    Store-->>PostEp: PostCommentResponse
    PostEp-->>Api: 201 Created
    Api-->>Page: 新评论对象
    Page->>Page: 评论区插入新评论
    Page->>Api: trackPostEvents([{post_id, "comment_open"}])

    %% === 5. 删除帖子 ===
    User->>Page: 点击删除（仅自己的帖）
    Page->>Page: 确认弹窗
    Page->>Api: deletePost(post_id, user_id)
    Api->>PostEp: DELETE /posts/{post_id}?user_id=...
    PostEp->>Store: delete_post(post_id, user_id)
    Store->>Store: 校验 author_user_id == user_id
    Store->>DB: DELETE posts (级联清理 likes/comments/events)
    DB-->>Store: OK
    Store-->>PostEp: OK
    PostEp-->>Api: 204 No Content
    PostEp->>Pipeline: 缓存失效
    Api-->>Page: 204
    Page->>Page: 从信息流移除该帖
```

**图 2-2** 顺序图（一次完整的帖子发布→浏览→互动→删除消息流）

---

## 2.3 协作图

协作图与顺序图信息等价，强调对象之间的连接和带编号的消息序列。RecommendationPipeline 和 PostStore 处于协作中心。

```mermaid
graph TD
    User(("学生用户<br/>Actor"))

    subgraph Boundary["Boundary 边界层"]
        Page["PostsPage<br/>前端主界面"]
        Api["postsApi<br/>HTTP 请求封装"]
        PostEp["posts.py<br/>帖子 HTTP 路由"]
        RecoEp["recommendations.py<br/>推荐 HTTP 路由"]
    end

    subgraph Control["Control 控制层"]
        Pipeline["RecommendationPipeline<br/>推荐流水线编排"]
        Recall["OnlineVectorRecall<br/>+ OnlinePopularityRecall<br/>多路召回"]
        Store["PostStore<br/>帖子 CRUD 持久化"]
    end

    subgraph Entity["Entity 实体/数据层"]
        DB[("SQLite<br/>posts / post_likes<br/>post_comments<br/>post_comment_likes<br/>post_events")]
    end

    %% 编号消息
    User -->|"1. 进入板块"| Page
    Page -->|"2. fetchRecommendations()"| Api
    Api -->|"3. GET /reco/recommendations"| RecoEp
    RecoEp -->|"4. recommend()"| Pipeline
    Pipeline -->|"5. 多路召回"| Recall
    Pipeline -->|"6. 读帖子库 + 行为数据"| Store
    Store -->|"7. SELECT/INSERT"| DB
    RecoEp -.->|"5a. sort=hot/latest 直读"| Store

    User -->|"8. 打开发布子界面"| Page
    Page -->|"9. createPost()"| Api
    Api -->|"10. POST /posts"| PostEp
    PostEp -->|"11. create_post()"| Store
    Store -->|"12. INSERT posts"| DB
    PostEp -.->|"11a. 缓存失效"| Pipeline

    User -->|"13. 点赞/取消点赞"| Page
    Page -->|"14. setPostLiked()"| Api
    Api -->|"15. POST/DELETE /like"| PostEp
    PostEp -->|"16. set_liked() 幂等"| Store
    Store -->|"17. INSERT/DELETE + UPDATE count"| DB

    User -->|"18. 展开评论区/发表评论"| Page
    Page -->|"19. fetchPostComments() / createPostComment()"| Api
    Api -->|"20. GET/POST /comments"| PostEp
    PostEp -->|"21. get_comments() / create_comment()"| Store
    Store -->|"22. 校验层级 + 读写"| DB

    User -->|"23. 删除自己的帖子"| Page
    Page -->|"24. deletePost()"| Api
    Api -->|"25. DELETE /posts/{id}"| PostEp
    PostEp -->|"26. delete_post() 校验作者"| Store
    Store -->|"27. DELETE CASCADE"| DB
    PostEp -.->|"26a. 缓存失效"| Pipeline

    Page -->|"28. trackPostEvents() 批量埋点"| Api
    Api -->|"29. POST /posts/events"| PostEp
    PostEp -->|"30. track_events()"| Store
    Store -->|"31. INSERT post_events"| DB

    style User fill:#FFD700,stroke:#B8860B
    style DB fill:#D5E8F0,stroke:#4A90D9
    style Pipeline fill:#E8F5E9,stroke:#2E7D32
    style Store fill:#E8F5E9,stroke:#2E7D32
```

**图 2-3** 协作图（通信图，编号 1–31 展示对象间消息传递；虚线箭头为可选路径或副作用）

---

## 图与文档的对应关系

| 本文图号 | docx 节 | 说明 |
|----------|---------|------|
| 图 2-1 | 2.1 VOPC 类图 | Boundary/Control/Entity 静态结构与依赖 |
| 图 2-2 | 2.2 顺序图 | 按时间顺序的完整交互消息流 |
| 图 2-3 | 2.3 协作图 | 对象间带编号消息的连接关系 |
