create table if not exists shops(
 id char(32) primary key, name varchar(50) not null, points bigint not null default 0,
 cap int not null default 0, spent bigint not null default 0, frozen int not null default 0,
 check(points>=0),check(frozen>=0),check(spent>=0)
);
create table if not exists users(
 id char(32) primary key, username varchar(40) unique not null, shop char(32) references shops(id),
 kind varchar(16) not null, passhash varchar(128) not null, active boolean default true not null,
 rev int default 1, failures int default 0, blocked bigint default 0,
 foreign key(shop) references shops(id)
);
create table if not exists packages(
 id char(32) primary key,title varchar(50) not null,fen int not null,points int not null,active boolean default true
);
insert ignore into packages(id,title,fen,points) values('basic','起步包',2900,100),('growth','成长包',9900,400),('pro','团队包',29900,1350);
create table if not exists purchases(
 id char(32) primary key,shop char(32) not null,who varchar(40) not null, pkg char(32) not null,
 title varchar(50) not null,points int not null,fen int not null,state varchar(16) not null,
 refno varchar(72) unique,nonce varchar(64) not null, created bigint not null,
 unique(shop,nonce),foreign key(shop) references shops(id)
);
create table if not exists ledger(
 seq bigint primary key auto_increment,shop char(32) not null,kind varchar(24) not null,
 ref char(32) not null,delta int not null,balance bigint not null,actor varchar(40) not null,created bigint not null,
 unique(shop,kind,ref),foreign key(shop) references shops(id)
);
create table if not exists activity(
 seq bigint primary key auto_increment,shop char(32),actor varchar(40) not null,subject varchar(40) not null,
 action varchar(40) not null,detail mediumtext not null,created bigint not null,index(shop,subject,seq)
);
create table if not exists catalog(
 shop char(32) not null,id char(32) not null,kind varchar(12) not null,body text not null,
 code varchar(80),variant char(64),created bigint not null,
 primary key(shop,id),unique(shop,kind,code),unique(shop,variant),foreign key(shop) references shops(id)
);
create table if not exists uploads(shop char(32) not null,asset char(64) not null,primary key(shop,asset));
create table if not exists jobs(
 id char(32) primary key, shop char(32) not null,author varchar(40) not null, sku char(32) not null,
 nonce varchar(64) not null, original text not null, cmd mediumtext not null, result mediumtext not null,
 stage varchar(20) not null, rev int not null default 1, changed bigint not null, created bigint not null,
 reviewer varchar(40),note varchar(180), route varchar(20) not null,provider varchar(30), remote_id varchar(150),
 reserved int not null default 0,estimate int not null default 0, charge int not null default 0,
 reason varchar(200), progress int not null default 0, lease char(32), until_ms bigint, attempts int not null default 0,
 unique(shop,nonce),index(stage,until_ms),index(shop,changed),foreign key(shop) references shops(id)
);

create table if not exists editions(
 id char(32) primary key, shop char(32) not null, flow char(32) unique not null,
 sku char(32) not null, edition int not null, stage varchar(16) not null, memo varchar(320) not null,
 channel varchar(40),post varchar(160),rev int not null,changed bigint not null,
 unique(shop,sku,edition),unique(shop,channel,post),foreign key(flow) references jobs(id)
);
create table if not exists receipts(
 id char(32) primary key, shop char(32) not null, eid char(32) not null, cents bigint not null,
 receipt varchar(96) not null,created bigint not null, unique(shop,receipt),
 foreign key(eid) references editions(id),check(cents>0)
);
create table if not exists withdrawals(
 id char(32) primary key,shop char(32) not null,author varchar(40) not null,cents bigint not null,
 stage varchar(16) not null,refno varchar(96) unique,note varchar(180),actor varchar(40),
 nonce char(36) not null,created bigint not null,changed bigint not null,
 unique(shop,nonce),foreign key(shop) references shops(id),check(cents>0)
);
create table if not exists allowances(
 shop char(32) not null, username varchar(40) not null,points bigint not null,
 primary key(shop,username),check(points>=0)
);
create table if not exists transfers(
 shop char(32) not null,nonce char(36) not null,username varchar(40) not null,delta int not null,
 primary key(shop,nonce)
);
create table if not exists member_holds(
 job_id char(32) primary key,shop char(32) not null,username varchar(40) not null,
 foreign key(job_id) references jobs(id)
);
create table if not exists episodes(
 eid char(32) primary key, shop char(32) not null,series varchar(64) not null, episode int not null,
 foreign key(eid) references editions(id),index(shop,series,episode)
);
create table if not exists member_events(
 seq bigint primary key auto_increment,shop char(32) not null,username varchar(40) not null,
 ref char(32) not null, kind varchar(24) not null,delta int not null,balance bigint not null,
 created bigint not null, unique(shop,ref,kind),index(shop,username,seq)
);
